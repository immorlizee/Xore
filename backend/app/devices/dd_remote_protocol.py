"""Pure-Python DD-Remote virtual display client protocol (2B: zero Go binary dependency).

Implements the Android Host (`com.ybblab.ddremote`, port 47820) wire protocol:
- TLS self-signed X.509 DER SubjectPublicKeyInfo (SPKI) SHA-256 extraction & key pinning
- `POST /api/pair` (6-digit pairing code + mandatory 64-hex SPKI channel binding)
- `GET /api/lock` & `POST /api/unlock` (`X-DD-Unlock` session grant)
- `GET /api/status` (virtual screen `displayId`, resolution, engine health)
- `GET /api/frame` (`image/jpeg` virtual screen frame) & `/ws` / `/ws/video` binary packet framing:
    - `0x01`: `[0x01][8-byte BE frameAtMs][JPEG bytes]`
    - `0x02`: `[0x02][1-byte flags][4-byte BE streamId][8-byte BE ptsUs][H.264 NAL bytes]`
    - `0x03`: `[0x03][audio frame bytes]`
- `POST /api/{tap,swipe,key,text,launch}` isolated virtual display input & app routing
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import socket
import ssl
import struct
from dataclasses import dataclass
from typing import Any

DD_REMOTE_DEFAULT_PORT = 47820
DD_REMOTE_PACKAGE = "com.ybblab.ddremote"

PACKET_TYPE_JPEG = 0x01
PACKET_TYPE_H264 = 0x02
PACKET_TYPE_AUDIO = 0x03


class DDRemoteProtocolError(RuntimeError):
    """Raised when DD-Remote TLS handshake, key pinning, or protocol exchange fails."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code


@dataclass(frozen=True)
class DDRemoteFramePacket:
    packet_type: int
    payload: bytes
    frame_at_ms: int | None = None
    stream_id: int | None = None
    pts_us: int | None = None
    flags: int = 0

    @property
    def is_jpeg(self) -> bool:
        return self.packet_type == PACKET_TYPE_JPEG

    @property
    def is_h264(self) -> bool:
        return self.packet_type == PACKET_TYPE_H264

    @property
    def is_keyframe(self) -> bool:
        return self.packet_type == PACKET_TYPE_H264 and bool(self.flags & 0x01)


@dataclass
class DDRemoteHostStatus:
    ok: bool
    display_id: int
    width: int | None = None
    height: int | None = None
    density_dpi: int | None = None
    spki_sha256: str | None = None
    raw: dict[str, Any] | None = None


def _read_der_element(buf: bytes, offset: int) -> tuple[int, int, int, int]:
    """Read one ASN.1 DER TLV at `offset`.

    Returns `(tag, elem_start, val_start, elem_end)`.
    Raises `ValueError` on truncated or indefinite-length BER data.
    """
    n = len(buf)
    if offset >= n:
        raise ValueError("ASN.1 DER buffer truncated before tag")
    elem_start = offset
    tag = buf[offset]
    offset += 1
    if (tag & 0x1F) == 0x1F:
        while offset < n and (buf[offset] & 0x80):
            offset += 1
        if offset >= n:
            raise ValueError("ASN.1 high-tag-number truncated")
        offset += 1

    if offset >= n:
        raise ValueError("ASN.1 DER buffer truncated before length")
    first_len = buf[offset]
    offset += 1
    if first_len < 0x80:
        length = first_len
    elif first_len == 0x80:
        raise ValueError("Indefinite BER length is not valid in DER X.509 certificate")
    else:
        num_len_bytes = first_len & 0x7F
        if num_len_bytes > 4 or offset + num_len_bytes > n:
            raise ValueError("Invalid ASN.1 DER length bytes")
        length = int.from_bytes(buf[offset : offset + num_len_bytes], "big")
        offset += num_len_bytes

    val_start = offset
    elem_end = val_start + length
    if elem_end > n:
        raise ValueError("ASN.1 DER element exceeds buffer length")
    return tag, elem_start, val_start, elem_end


def extract_spki_sha256_from_der_cert(der_cert: bytes) -> str:
    """Extract raw `SubjectPublicKeyInfo` DER from an X.509 DER certificate and return SHA-256 hex.

    Matches Android `X509Certificate.publicKey.encoded` SHA-256 used by `TlsIdentity.kt`.
    """
    if not der_cert:
        raise ValueError("Empty DER certificate")

    # Certificate ::= SEQUENCE { tbsCertificate, signatureAlgorithm, signatureValue }
    cert_tag, _, cert_val_start, cert_end = _read_der_element(der_cert, 0)
    if cert_tag != 0x30:
        raise ValueError(f"Expected X.509 Certificate SEQUENCE (0x30), got 0x{cert_tag:02x}")

    # TBSCertificate ::= SEQUENCE { [0] version OPTIONAL, serialNumber, signature,
    #                               issuer, validity, subject, subjectPublicKeyInfo, ... }
    tbs_tag, _, tbs_val_start, tbs_end = _read_der_element(der_cert, cert_val_start)
    if tbs_tag != 0x30 or tbs_end > cert_end:
        raise ValueError("Malformed X.509 TBSCertificate SEQUENCE")

    cursor = tbs_val_start
    first_tag, _, _, first_end = _read_der_element(der_cert, cursor)
    if first_tag == 0xA0:
        # Explicit [0] version present (X.509 v2/v3); skip it, then skip 5 fields
        cursor = first_end
        fields_before_spki = 5
    else:
        # X.509 v1 without explicit [0] version: first element was serialNumber; skip 4 more
        cursor = first_end
        fields_before_spki = 4

    for _ in range(fields_before_spki):
        if cursor >= tbs_end:
            raise ValueError("TBSCertificate ended before subjectPublicKeyInfo")
        _, _, _, cursor = _read_der_element(der_cert, cursor)

    if cursor >= tbs_end:
        raise ValueError("Missing subjectPublicKeyInfo in TBSCertificate")
    spki_tag, spki_start, _, spki_end = _read_der_element(der_cert, cursor)
    if spki_tag != 0x30 or spki_end > tbs_end:
        raise ValueError(f"Invalid SubjectPublicKeyInfo tag 0x{spki_tag:02x}")

    spki_der = der_cert[spki_start:spki_end]
    return hashlib.sha256(spki_der).hexdigest().lower()


def normalize_spki_hex(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().lower().replace(":", "").replace(" ", "")
    if len(cleaned) != 64 or any(ch not in "0123456789abcdef" for ch in cleaned):
        raise ValueError("SPKI 指纹必须为 64 位十六进制 SHA-256 字符串")
    return cleaned


def parse_dd_remote_ws_packet(packet: bytes) -> DDRemoteFramePacket:
    """Decode a binary packet from DD-Remote `/ws` or `/ws/video`."""
    if not packet:
        raise ValueError("Empty DD-Remote binary packet")
    pkt_type = packet[0]
    if pkt_type == PACKET_TYPE_JPEG:
        if len(packet) <= 9:
            raise ValueError("DD-Remote JPEG packet (0x01) truncated (< 10 bytes)")
        (frame_at_ms,) = struct.unpack(">q", packet[1:9])
        jpeg_payload = packet[9:]
        return DDRemoteFramePacket(
            packet_type=PACKET_TYPE_JPEG,
            payload=jpeg_payload,
            frame_at_ms=frame_at_ms,
        )
    if pkt_type == PACKET_TYPE_H264:
        if len(packet) <= 14:
            raise ValueError("DD-Remote H.264 packet (0x02) truncated (< 15 bytes)")
        flags = packet[1]
        stream_id, pts_us = struct.unpack(">iq", packet[2:14])
        return DDRemoteFramePacket(
            packet_type=PACKET_TYPE_H264,
            payload=packet[14:],
            stream_id=stream_id,
            pts_us=pts_us,
            flags=flags,
        )
    if pkt_type == PACKET_TYPE_AUDIO:
        return DDRemoteFramePacket(
            packet_type=PACKET_TYPE_AUDIO,
            payload=packet[1:],
        )
    raise ValueError(f"Unsupported DD-Remote binary packet type: 0x{pkt_type:02x}")


def build_dd_remote_jpeg_packet(jpeg_bytes: bytes, frame_at_ms: int = 0) -> bytes:
    """Build a wire-compatible `0x01` JPEG packet (used in protocol tests & relays)."""
    return (
        bytes([PACKET_TYPE_JPEG])
        + struct.unpack_from("8s", struct.pack(">q", frame_at_ms))[0]
        + jpeg_bytes
    )


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPSConnection over DD-Remote's self-signed TLS cert with mandatory SPKI pinning."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        timeout: float = 3.5,
        pinned_spki_sha256: str | None = None,
    ) -> None:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        super().__init__(host, port, timeout=timeout, context=ctx)
        self._pinned_spki = normalize_spki_hex(pinned_spki_sha256)
        self.peer_spki_sha256: str | None = None

    def connect(self) -> None:
        super().connect()
        if not isinstance(self.sock, ssl.SSLSocket):
            raise DDRemoteProtocolError("DD-Remote 连接未升级为 TLS 套接字")
        der_cert = self.sock.getpeercert(binary_form=True)
        if not der_cert:
            self.close()
            raise DDRemoteProtocolError("DD-Remote 服务端未返回 X.509 TLS 证书")
        actual_spki = extract_spki_sha256_from_der_cert(der_cert)
        self.peer_spki_sha256 = actual_spki
        if self._pinned_spki and actual_spki != self._pinned_spki:
            self.close()
            raise DDRemoteProtocolError(
                "DD-Remote 设备 TLS 公钥指纹 (SPKI) 不匹配，已拦截潜在中间人连接，请重新核对配对",
                status_code=403,
                error_code="spki_mismatch",
            )


def _format_dd_connect_error(host: str, port: int, exc: OSError) -> str:
    msg = str(exc)
    if isinstance(exc, ssl.SSLEOFError) or "UNEXPECTED_EOF_WHILE_READING" in msg:
        if host == "127.0.0.1":
            return (
                f"无法连接 DD-Remote 转发端口 127.0.0.1:{port}（对端立即断开 TLS 握手）："
                "手机端 DD-Remote 可能未启动、仅监听 Tailscale 网卡而未监听本机 47820，"
                "请关闭「优先使用 ADB 端口转发」并直接填写手机 IP 后重试。"
            )
        return (
            f"无法连接 DD-Remote 端口 {host}:{port}（对端立即断开 TLS 握手）："
            "请确认手机 DD-Remote 服务已启动且目标 IP 与端口正确。"
        )
    return f"无法连接 DD-Remote 端口 {host}:{port}: {exc}"


class DDRemoteProtocolClient:
    """Pure-Python client speaking DD-Remote's HTTPS + WebSocket virtual screen protocol."""

    def __init__(self, timeout: float = 3.5) -> None:
        self._timeout = timeout

    def probe_spki_sha256(self, host: str, port: int = DD_REMOTE_DEFAULT_PORT) -> str:
        """Perform a TLS handshake to read the phone's 64-hex SPKI SHA-256 fingerprint."""
        conn = _PinnedHTTPSConnection(host, port, timeout=self._timeout)
        try:
            conn.connect()
            if not conn.peer_spki_sha256:
                raise DDRemoteProtocolError("未能提取 DD-Remote TLS 公钥指纹")
            return conn.peer_spki_sha256
        except OSError as exc:
            raise DDRemoteProtocolError(_format_dd_connect_error(host, port, exc)) from exc
        finally:
            conn.close()

    def _request(
        self,
        method: str,
        host: str,
        port: int,
        path: str,
        *,
        token: str | None = None,
        unlock_grant: str | None = None,
        pinned_spki_sha256: str | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, str], bytes, str]:
        conn = _PinnedHTTPSConnection(
            host,
            port,
            timeout=self._timeout,
            pinned_spki_sha256=pinned_spki_sha256,
        )
        try:
            conn.connect()
            peer_spki = conn.peer_spki_sha256 or ""
            headers: dict[str, str] = {
                "Host": f"{host}:{port}",
                "User-Agent": "Xore-Controller/0.2",
            }
            if token:
                headers["Authorization"] = f"Bearer {token}"
            if unlock_grant:
                headers["X-DD-Unlock"] = unlock_grant

            body_bytes: bytes | None = None
            if json_body is not None:
                body_bytes = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
                headers["Content-Type"] = "application/json; charset=utf-8"
                headers["Content-Length"] = str(len(body_bytes))

            conn.request(method, path, body=body_bytes, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_headers, raw, peer_spki
        except DDRemoteProtocolError:
            raise
        except OSError as exc:
            raise DDRemoteProtocolError(_format_dd_connect_error(host, port, exc)) from exc
        finally:
            conn.close()

    @staticmethod
    def _parse_json_or_raise(status: int, raw: bytes, context: str) -> dict[str, Any]:
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DDRemoteProtocolError(
                f"DD-Remote {context} 返回非预期响应 (HTTP {status})",
                status_code=status,
            ) from exc

        if not isinstance(data, dict):
            raise DDRemoteProtocolError(f"DD-Remote {context} 返回格式错误", status_code=status)

        if status >= 400:
            err_code = str(data.get("error") or f"http_{status}")
            reason = data.get("reason")
            tries = data.get("triesLeft")
            extra = f" (reason={reason})" if reason else ""
            if tries is not None:
                extra += f" [剩余尝试次数: {tries}]"
            raise DDRemoteProtocolError(
                f"DD-Remote {context} 拒绝请求: {err_code}{extra}",
                status_code=status,
                error_code=err_code,
            )
        return data

    def pair(
        self,
        host: str,
        port: int,
        code: str,
        *,
        expected_spki_sha256: str | None = None,
        client_name: str = "Xore Desktop",
    ) -> dict[str, Any]:
        """Redeem a 6-digit DD-Remote pairing code with mandatory TLS SPKI channel binding."""
        clean_code = code.strip()
        if not clean_code:
            raise ValueError("DD-Remote 配对码不能为空")

        verified_spki = normalize_spki_hex(expected_spki_sha256) or self.probe_spki_sha256(
            host, port
        )
        payload = {
            "code": clean_code,
            "expectedKey": verified_spki,
            "via": "lan",
            "device": {
                "name": client_name,
                "platform": "windows",
                "model": "PC",
                "os": "Windows",
                "client": "Xore",
            },
        }
        status, _, raw, peer_spki = self._request(
            "POST",
            host,
            port,
            "/api/pair",
            pinned_spki_sha256=verified_spki,
            json_body=payload,
        )
        data = self._parse_json_or_raise(status, raw, "配对 (/api/pair)")
        token = str(data.get("token") or "").strip()
        if not token:
            raise DDRemoteProtocolError("DD-Remote 配对响应缺少 Bearer token", status_code=status)
        return {
            "token": token,
            "device_id": data.get("deviceId"),
            "device_name": data.get("deviceName"),
            "spki_sha256": peer_spki,
        }

    def get_lock_status(
        self,
        host: str,
        port: int,
        token: str,
        *,
        pinned_spki_sha256: str | None = None,
    ) -> dict[str, Any]:
        status, _, raw, _ = self._request(
            "GET",
            host,
            port,
            "/api/lock",
            token=token,
            pinned_spki_sha256=pinned_spki_sha256,
        )
        return self._parse_json_or_raise(status, raw, "查询锁状态 (/api/lock)")

    def unlock(
        self,
        host: str,
        port: int,
        token: str,
        password: str,
        *,
        pinned_spki_sha256: str | None = None,
    ) -> str:
        """Submit access password to `POST /api/unlock` and return `X-DD-Unlock` grant."""
        status, _, raw, _ = self._request(
            "POST",
            host,
            port,
            "/api/unlock",
            token=token,
            pinned_spki_sha256=pinned_spki_sha256,
            json_body={"password": password},
        )
        data = self._parse_json_or_raise(status, raw, "解锁访问密码 (/api/unlock)")
        grant = str(data.get("grant") or "").strip()
        if not grant:
            raise DDRemoteProtocolError("DD-Remote 解锁成功但未返回 grant 令牌", status_code=status)
        return grant

    def get_status(
        self,
        host: str,
        port: int,
        token: str,
        unlock_grant: str,
        *,
        pinned_spki_sha256: str | None = None,
    ) -> DDRemoteHostStatus:
        """Query `GET /api/status` for virtual screen `displayId` and resolution."""
        status, _, raw, peer_spki = self._request(
            "GET",
            host,
            port,
            "/api/status",
            token=token,
            unlock_grant=unlock_grant,
            pinned_spki_sha256=pinned_spki_sha256,
        )
        data = self._parse_json_or_raise(status, raw, "虚拟屏状态 (/api/status)")
        raw_disp = data.get("display", data.get("displayId", 0))
        try:
            display_id = int(raw_disp) if raw_disp is not None else 0
        except (TypeError, ValueError):
            display_id = 0
        width = (
            int(data["width"]) if isinstance(data.get("width"), int) and data["width"] > 0 else None
        )
        height = (
            int(data["height"])
            if isinstance(data.get("height"), int) and data["height"] > 0
            else None
        )
        density = (
            int(data["density"])
            if isinstance(data.get("density"), int) and data["density"] > 0
            else None
        )
        return DDRemoteHostStatus(
            ok=bool(data.get("ok", True)),
            display_id=max(0, display_id),
            width=width,
            height=height,
            density_dpi=density,
            spki_sha256=peer_spki,
            raw=data,
        )

    def fetch_jpeg_frame(
        self,
        host: str,
        port: int,
        token: str,
        unlock_grant: str,
        *,
        pinned_spki_sha256: str | None = None,
    ) -> bytes | None:
        """Fetch one isolated virtual display JPEG frame via `GET /api/frame`."""
        status, headers, raw, _ = self._request(
            "GET",
            host,
            port,
            "/api/frame",
            token=token,
            unlock_grant=unlock_grant,
            pinned_spki_sha256=pinned_spki_sha256,
        )
        if status == 200 and raw.startswith(b"\xff\xd8"):
            return raw
        if status >= 400 and "json" in headers.get("content-type", "").lower():
            self._parse_json_or_raise(status, raw, "获取虚拟屏画面 (/api/frame)")
        return None

    def send_action(
        self,
        host: str,
        port: int,
        token: str,
        unlock_grant: str,
        op: str,
        payload: dict[str, Any],
        *,
        pinned_spki_sha256: str | None = None,
    ) -> tuple[bool, dict[str, Any]]:
        """Execute `/api/{tap,touch,swipe,key,text,launch}` on the isolated virtual display."""
        if op not in {"tap", "touch", "swipe", "key", "text", "launch"}:
            raise ValueError(f"Unsupported DD-Remote action endpoint: {op}")
        status, _, raw, _ = self._request(
            "POST",
            host,
            port,
            f"/api/{op}",
            token=token,
            unlock_grant=unlock_grant,
            pinned_spki_sha256=pinned_spki_sha256,
            json_body=payload,
        )
        data = self._parse_json_or_raise(status, raw, f"虚拟屏操作 (/api/{op})")
        return bool(data.get("ok", status == 200)), data

    def read_ws_jpeg_frame_once(
        self,
        host: str,
        port: int,
        token: str,
        unlock_grant: str,
        *,
        pinned_spki_sha256: str | None = None,
    ) -> bytes | None:
        """Upgrade `/ws` over pinned TLS, send JSON auth frame, and read one `0x01` JPEG."""
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        pinned = normalize_spki_hex(pinned_spki_sha256)

        with socket.create_connection((host, port), timeout=self._timeout) as raw_sock:
            with ctx.wrap_socket(raw_sock, server_hostname=host) as tls_sock:
                der_cert = tls_sock.getpeercert(binary_form=True)
                if not der_cert:
                    raise DDRemoteProtocolError("DD-Remote WebSocket 未提供 TLS 证书")
                actual_spki = extract_spki_sha256_from_der_cert(der_cert)
                if pinned and actual_spki != pinned:
                    raise DDRemoteProtocolError(
                        "DD-Remote WebSocket TLS SPKI 指纹校验失败",
                        status_code=403,
                        error_code="spki_mismatch",
                    )

                ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
                req = (
                    f"GET /ws HTTP/1.1\r\n"
                    f"Host: {host}:{port}\r\n"
                    f"Upgrade: websocket\r\n"
                    f"Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Version: 13\r\n"
                    f"Sec-WebSocket-Key: {ws_key}\r\n\r\n"
                )
                tls_sock.sendall(req.encode("ascii"))
                header_buf = b""
                while b"\r\n\r\n" not in header_buf:
                    chunk = tls_sock.recv(1024)
                    if not chunk:
                        return None
                    header_buf += chunk
                    if len(header_buf) > 16384:
                        return None
                head_bytes, leftover = header_buf.split(b"\r\n\r\n", 1)
                if b" 101 " not in head_bytes.splitlines()[0]:
                    return None

                # First WS text frame MUST be {"type":"auth","token":...,"unlock":...}
                auth_msg = json.dumps(
                    {
                        "type": "auth",
                        "token": token,
                        "unlock": unlock_grant,
                        "h264": False,
                    }
                ).encode("utf-8")
                tls_sock.sendall(_encode_client_ws_frame(0x01, auth_msg))

                reader = _SimpleWsFrameReader(tls_sock, leftover)
                for _ in range(8):
                    opcode, payload = reader.read_frame()
                    if opcode == 0x08:  # Close
                        return None
                    if opcode == 0x02 and payload:
                        pkt = parse_dd_remote_ws_packet(payload)
                        if pkt.is_jpeg and pkt.payload.startswith(b"\xff\xd8"):
                            return pkt.payload
        return None


def _encode_client_ws_frame(opcode: int, payload: bytes) -> bytes:
    """Encode a masked RFC 6455 client-to-server WebSocket frame."""
    mask_key = os.urandom(4)
    first_byte = 0x80 | (opcode & 0x0F)
    length = len(payload)
    if length < 126:
        header = bytes([first_byte, 0x80 | length])
    elif length < 65536:
        header = bytes([first_byte, 0x80 | 126]) + struct.pack(">H", length)
    else:
        header = bytes([first_byte, 0x80 | 127]) + struct.pack(">Q", length)
    masked = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
    return header + mask_key + masked


class _SimpleWsFrameReader:
    def __init__(self, sock: ssl.SSLSocket | socket.socket, initial: bytes = b"") -> None:
        self._sock = sock
        self._buf = bytearray(initial)

    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self._sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise EOFError("WebSocket closed while reading frame")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def read_frame(self) -> tuple[int, bytes]:
        b0, b1 = self._read_exact(2)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        if length == 126:
            (length,) = struct.unpack(">H", self._read_exact(2))
        elif length == 127:
            (length,) = struct.unpack(">Q", self._read_exact(8))
        if length > 2 * 1024 * 1024:
            raise ValueError("WebSocket frame exceeds 2MB safety cap")
        mask_key = self._read_exact(4) if masked else b""
        payload = self._read_exact(length)
        if masked:
            payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
        return opcode, payload
