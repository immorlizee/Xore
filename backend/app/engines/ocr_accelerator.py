"""RapidOCR-ONNX Screen Reading Accelerator & Social Post/Comment Digest Engine (Phase D / 4A).

Bridges Layer 2 of the 3-tier recognition funnel:
  Layer 1: Accessibility Tree (`tree_gate.py`)
  Layer 2: RapidOCR-ONNX (`ocr_accelerator.py` reusing singleton `OCRService`)
  Layer 3: VLM Vision fallback (`Mobilerun Vision` / `UITarsEngine`)

Capabilities:
- Millisecond screen text + coordinate extraction & keyword target locating;
- Compact coordinate-annotated text context formatting for low-token LLM injection;
- Structured post summarization (title, body digest, `#hashtags`, engagement metrics);
- Captcha / slider / platform risk warning popup detection (links to Layer 5 Circuit Breaker);
- Multi-page rolling comment deduplication & buyer lead / pain-point intent tagging;
- Own works 7-day average views & interaction drop calculation (`> 40%` circuit trip check).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable

from app.api.ws import get_latest_stream_frame_jpeg
from app.devices.adb import ADBManager
from app.devices.transport import TransportManager
from app.engines.tree_gate import PrunedElement, inspect_and_prune_tree
from app.schemas.social_ops import (
    ExtractedCommentItem,
    LeadIntentType,
    OCRRuntimeStatus,
    OCRTextLine,
    OwnMetrics7dSnapshot,
    OwnMetricsEvaluateRequest,
    ScreenPostDigest,
    SocialPlatform,
)
from app.services.ocr_service import OCRService

_HASHTAG_RE = re.compile(r"#([^\s#，,。！？!?:：;；、\[\]【】]{1,24})")
_CLOCK_OR_STATUS_RE = re.compile(
    r"^(?:\d{1,2}:\d{2}|\d{1,3}%|[45]G|HD|WIFI|VoLTE|\d+(?:\.\d+)?\s*[KM]B/s)$",
    re.IGNORECASE,
)
_COMMENT_HEADER_RE = re.compile(
    r"(?:共\s*\d+\s*条评论|全部评论|\d+\s*条评论|全部留言|留言\s*·?\s*\d+)"
)
_COMMENT_TAIL_NOISE_RE = re.compile(
    r"(?:\s*(?:刚刚|\d+\s*(?:分钟|小时|天)前|昨天\s*\d{0,2}:?\d{0,2}|\d{2}-\d{2})"
    r"(?:\s*[\u4e00-\u9fa5]{2,8})?(?:\s*回复)?)$"
)
_CN_COUNT_RE = re.compile(r"(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>[万wWkK千]?)")

_CHROME_NOISE_WORDS = frozenset(
    {
        "首页",
        "发现",
        "关注",
        "消息",
        "我",
        "朋友",
        "商城",
        "直播",
        "同城",
        "团购",
        "返回",
        "分享",
        "说点什么...",
        "说点什么",
        "善语结善缘，恶言伤人心",
        "发条有爱的评论吧",
        "看一看",
        "卖闲置",
    }
)

_RISK_OR_CAPTCHA_PHRASES: tuple[str, ...] = (
    "拖动下方滑块",
    "请拖动滑块",
    "完成拼图验证",
    "安全验证",
    "人机验证",
    "请完成验证",
    "访问过于频繁",
    "操作过于频繁",
    "账号存在异常",
    "涉嫌违规",
    "违规处罚",
    "限流通知",
    "账号已被封禁",
    "暂时限制登录",
)

_PURCHASE_KEYWORDS: tuple[str, ...] = (
    "求链接",
    "怎么买",
    "多少钱",
    "什么价",
    "有货吗",
    "私个链接",
    "发个链接",
    "在不在",
    "诚心要",
    "还能刀",
    "最低多少",
    "+1",
    "求购",
    "有同款",
    "哪里买",
    "怎么拍",
)

_PAIN_POINT_KEYWORDS: tuple[str, ...] = (
    "踩雷",
    "避坑",
    "求推荐",
    "怎么选",
    "不好用",
    "卡顿",
    "发热",
    "续航崩",
    "掉电快",
    "后悔",
    "纠结",
    "痛点",
    "求助",
    "翻车",
    "太贵了",
)

_COMPARISON_KEYWORDS: tuple[str, ...] = (
    "对比",
    "还是买",
    "哪个好",
    "有什么区别",
    "平替",
    "差距大吗",
)


def parse_chinese_count(raw: str) -> int:
    """Parse Chinese social metric text like `'1.2万'`, `'3.4w'`, `'856'` into int."""
    m = _CN_COUNT_RE.search(raw.strip())
    if not m:
        return 0
    val = float(m.group("num"))
    unit = m.group("unit").lower()
    if unit in ("万", "w"):
        return int(round(val * 10000))
    if unit in ("千", "k"):
        return int(round(val * 1000))
    return int(round(val))


def detect_risk_or_captcha(texts: Iterable[str]) -> str | None:
    """Return matched risk/captcha phrase if any screen text indicates slider/warning."""
    combined = "\n".join(texts)
    for phrase in _RISK_OR_CAPTCHA_PHRASES:
        if phrase in combined:
            return f"检测到风控/验证特征词：「{phrase}」"
    return None


def classify_comment_lead_intent(text: str) -> tuple[LeadIntentType, list[str]]:
    """Classify a comment into buyer inquiry / pain point / comparison / general."""
    clean = text.strip()
    lower = clean.lower()

    buy_hits = [kw for kw in _PURCHASE_KEYWORDS if kw.lower() in lower]
    if buy_hits:
        return LeadIntentType.PURCHASE_INQUIRY, buy_hits

    pain_hits = [kw for kw in _PAIN_POINT_KEYWORDS if kw.lower() in lower]
    if pain_hits:
        return LeadIntentType.PAIN_POINT, pain_hits

    cmp_hits = [kw for kw in _COMPARISON_KEYWORDS if kw.lower() in lower]
    if cmp_hits:
        return LeadIntentType.COMPARISON, cmp_hits

    return LeadIntentType.OTHER, []


def normalize_comment_fingerprint(text: str) -> tuple[str, str]:
    """Strip timestamp/location tail noise and produce `(cleaned_content, 12-char sha1)`."""
    cleaned = _COMMENT_TAIL_NOISE_RE.sub("", text.strip()).strip()
    compact = re.sub(r"[\s\W_]+", "", cleaned.lower())
    seed = compact if compact else cleaned.lower()
    fp = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:12]
    return cleaned, fp


def merge_and_deduplicate_comments(
    raw_comments: Iterable[str | tuple[str, str]],
) -> list[ExtractedCommentItem]:
    """Deduplicate rolling multi-screen comments by normalized fingerprint."""
    seen_fps: set[str] = set()
    results: list[ExtractedCommentItem] = []

    for idx, entry in enumerate(raw_comments, start=1):
        if isinstance(entry, tuple):
            author, raw_text = entry[0].strip() or "匿名用户", entry[1].strip()
        else:
            raw_text = entry.strip()
            author = "匿名用户"
            if "：" in raw_text and raw_text.index("：") <= 16:
                parts = raw_text.split("：", 1)
                author, raw_text = parts[0].strip() or "匿名用户", parts[1].strip()
            elif ":" in raw_text and raw_text.index(":") <= 16:
                parts = raw_text.split(":", 1)
                author, raw_text = parts[0].strip() or "匿名用户", parts[1].strip()

        cleaned, fp = normalize_comment_fingerprint(raw_text)
        if len(cleaned) < 2 or cleaned in _CHROME_NOISE_WORDS:
            continue
        if fp in seen_fps:
            continue
        seen_fps.add(fp)

        intent, hits = classify_comment_lead_intent(cleaned)
        results.append(
            ExtractedCommentItem(
                comment_id=f"cmt_{fp}_{idx}",
                author=author,
                content=cleaned,
                intent=intent,
                matched_keywords=hits,
                fingerprint=fp,
            )
        )
    return results


def _is_noise_line(text: str) -> bool:
    s = text.strip()
    if not s:
        return True
    if s in _CHROME_NOISE_WORDS:
        return True
    if _CLOCK_OR_STATUS_RE.match(s):
        return True
    return False


class OCRAccelerator:
    """Layer-2 RapidOCR-ONNX accelerator for screen reading, post digest & comment mining."""

    def __init__(
        self,
        adb: ADBManager | None = None,
        transport: TransportManager | None = None,
    ) -> None:
        self._adb = adb or ADBManager()
        self._transport = transport

    def get_runtime_status(self) -> OCRRuntimeStatus:
        svc = OCRService.instance()
        try:
            svc._ensure_engine()
            return OCRRuntimeStatus(
                available=True,
                using_cuda=svc.using_cuda,
                active_provider=svc.active_provider,
                providers=list(svc.providers),
                fallback_reason=svc.fallback_reason,
            )
        except Exception as exc:
            return OCRRuntimeStatus(
                available=False,
                using_cuda=False,
                active_provider="unavailable",
                providers=[],
                fallback_reason=str(exc),
            )

    def recognize_frame(
        self,
        image_bytes: bytes,
        min_confidence: float = 0.55,
    ) -> tuple[list[OCRTextLine], float]:
        """Run RapidOCR-ONNX on PNG/JPEG bytes and return reading-order `OCRTextLine`s + ms."""
        svc = OCRService.instance()
        raw_items, elapsed_sec = svc.recognize_bytes(image_bytes)
        lines: list[OCRTextLine] = []
        for it in raw_items:
            conf = min(1.0, max(0.0, float(it.confidence)))
            if conf < min_confidence:
                continue
            txt = it.text.strip()
            if not txt:
                continue
            lines.append(
                OCRTextLine(
                    text=txt,
                    confidence=round(conf, 4),
                    center_x=it.center_x,
                    center_y=it.center_y,
                    box=it.box,
                )
            )
        # Sort in natural reading order: top-to-bottom bands (28px tolerance), left-to-right
        lines.sort(key=lambda ln: (ln.center_y // 28, ln.center_x))
        return lines, round(elapsed_sec * 1000.0, 2)

    def locate_text_targets(
        self,
        lines: list[OCRTextLine],
        keyword: str,
        min_confidence: float = 0.68,
    ) -> list[OCRTextLine]:
        """Locate matching OCR text targets for 4A zero-VLM direct tap / disambiguation."""
        norm = keyword.strip().lower()
        if not norm:
            return []
        exact = [
            ln
            for ln in lines
            if ln.confidence >= min_confidence and ln.text.strip().lower() == norm
        ]
        if exact:
            return exact
        return [
            ln
            for ln in lines
            if ln.confidence >= min_confidence and norm in ln.text.strip().lower()
        ]

    def format_ocr_context_for_llm(
        self,
        lines: list[OCRTextLine],
        max_lines: int = 55,
    ) -> str:
        """Format OCR lines with pixel centers into ultra-compact prompt context."""
        rendered: list[str] = []
        for idx, ln in enumerate(lines[:max_lines], start=1):
            clean = ln.text.replace("\n", " ").strip()[:60]
            rendered.append(f"[OCR#{idx}] \"{clean}\" ({ln.center_x},{ln.center_y})")
        return "\n".join(rendered)

    def capture_device_frame(self, device_serial: str) -> bytes | None:
        """Capture frame from live stream cache first, falling back to Transport / ADB PNG."""
        frame = get_latest_stream_frame_jpeg(device_serial)
        if frame:
            return frame
        if self._transport is not None:
            frame, _ = self._transport.capture_frame(device_serial)
            if frame:
                return frame
        return self._adb.capture_screenshot_png(device_serial)

    def summarize_post_screen(
        self,
        serial_or_bytes: str | bytes | None = None,
        *,
        image_bytes: bytes | None = None,
        xml_text: str | None = None,
        ocr_lines_override: list[OCRTextLine] | None = None,
        device_serial: str = "offline",
        platform: SocialPlatform = SocialPlatform.XIAOHONGSHU,
        screen_width: int = 1080,
        screen_height: int = 2400,
    ) -> ScreenPostDigest:
        """Fuse Accessibility Tree + RapidOCR lines into a structured `ScreenPostDigest`."""
        if serial_or_bytes is not None:
            if isinstance(serial_or_bytes, bytes):
                image_bytes = serial_or_bytes
            elif isinstance(serial_or_bytes, str):
                device_serial = serial_or_bytes

        if image_bytes is None and device_serial != "offline":
            image_bytes = self.capture_device_frame(device_serial)

        if xml_text is None and device_serial != "offline":
            xml_text = self._adb.dump_ui_hierarchy_xml(device_serial)

        svc = OCRService.instance()
        ocr_lines: list[OCRTextLine] = []
        elapsed_ms = 0.0

        if ocr_lines_override is not None:
            ocr_lines = list(ocr_lines_override)
        elif image_bytes:
            ocr_lines, elapsed_ms = self.recognize_frame(image_bytes)

        tree_elements: list[PrunedElement] = []
        if xml_text:
            report = inspect_and_prune_tree(xml_text, screen_width, screen_height)
            tree_elements = report.elements

        # Build unified reading stream `(y, x, text)` preferring high-accuracy labels
        merged_entries: list[tuple[int, int, str]] = []
        seen_line_keys: set[tuple[str, int]] = set()

        for el in tree_elements:
            txt = el.label.strip()
            if not txt or txt in ("未命名按钮", "输入框"):
                continue
            key = (txt.lower(), el.center_y // 48)
            if key not in seen_line_keys:
                seen_line_keys.add(key)
                merged_entries.append((el.center_y, el.center_x, txt))

        for ln in ocr_lines:
            txt = ln.text.strip()
            if not txt:
                continue
            key = (txt.lower(), ln.center_y // 48)
            if key not in seen_line_keys:
                seen_line_keys.add(key)
                merged_entries.append((ln.center_y, ln.center_x, txt))

        merged_entries.sort(key=lambda item: (item[0] // 28, item[1]))
        all_texts = [t for _, _, t in merged_entries]

        # 1. Check captcha / risk warning first
        risk_detail = detect_risk_or_captcha(all_texts)

        # 2. Extract hashtags & engagement metrics
        hashtags: list[str] = []
        seen_tags: set[str] = set()
        likes_count = 0
        collects_count = 0
        comments_count = 0

        for txt in all_texts:
            for tag in _HASHTAG_RE.findall(txt):
                low = tag.lower()
                if low not in seen_tags:
                    seen_tags.add(low)
                    hashtags.append(tag)

            if any(k in txt for k in ("点赞", "获赞", "赞")) and any(ch.isdigit() for ch in txt):
                likes_count = max(likes_count, parse_chinese_count(txt))
            if any(k in txt for k in ("收藏", "想要")) and any(ch.isdigit() for ch in txt):
                collects_count = max(collects_count, parse_chinese_count(txt))
            if any(k in txt for k in ("评论", "留言")) and any(ch.isdigit() for ch in txt):
                comments_count = max(comments_count, parse_chinese_count(txt))

        # 3. Partition post content vs comment section
        content_lines: list[tuple[int, str]] = []
        raw_comment_candidates: list[str] = []
        in_comments = False

        for y, _, txt in merged_entries:
            if _is_noise_line(txt):
                continue
            if _COMMENT_HEADER_RE.search(txt):
                in_comments = True
                comments_count = max(comments_count, parse_chinese_count(txt))
                continue
            # Ignore post/footer metric counters (already extracted above)
            if any(k in txt for k in ("获赞", "点赞", "收藏", "想要", "转发", "分享")):
                continue
            # Ignore bottom action bar pure digits (e.g. y > 90% screen height & short numeric)
            if y > int(screen_height * 0.90) and len(txt) <= 8:
                continue
            if in_comments:
                raw_comment_candidates.append(txt)
            else:
                content_lines.append((y, txt))

        author = ""
        title = ""
        body_parts: list[str] = []

        for idx, (y, txt) in enumerate(content_lines):
            if not author and (
                txt.startswith("@")
                or (idx == 0 and y < int(screen_height * 0.16) and 2 <= len(txt) <= 18)
            ):
                author = txt.lstrip("@").strip()
                continue
            if not title and len(txt) >= 4:
                title = txt[:80]
                continue
            body_parts.append(txt)

        if not title and body_parts:
            title = body_parts.pop(0)[:80]

        body_summary = " ".join(body_parts).strip()[:420]
        extracted_comments = merge_and_deduplicate_comments(raw_comment_candidates)

        return ScreenPostDigest(
            device_serial=device_serial,
            platform=platform,
            title=title,
            author=author,
            body_summary=body_summary,
            hashtags=hashtags,
            likes_count=likes_count,
            collects_count=collects_count,
            comments_count=max(comments_count, len(extracted_comments)),
            risk_warning_detected=risk_detail is not None,
            risk_warning_detail=risk_detail,
            extracted_comments=extracted_comments,
            ocr_line_count=len(ocr_lines),
            tree_node_count=len(tree_elements),
            ocr_elapsed_ms=elapsed_ms,
            active_provider=svc.active_provider,
            llm_context_preview=self.format_ocr_context_for_llm(ocr_lines, max_lines=25),
        )

    def capture_and_summarize_device(
        self,
        device_serial: str,
        platform: SocialPlatform = SocialPlatform.XIAOHONGSHU,
        include_tree: bool = True,
    ) -> ScreenPostDigest:
        """Read live Android screen (read-only) and return structured `ScreenPostDigest`."""
        if self._transport is not None:
            width, height = self._transport.get_resolution(device_serial)
        else:
            width, height = self._adb.get_screen_size(device_serial)

        frame = self.capture_device_frame(device_serial)
        xml_text = self._adb.dump_ui_hierarchy_xml(device_serial) if include_tree else None
        return self.summarize_post_screen(
            image_bytes=frame,
            xml_text=xml_text,
            device_serial=device_serial,
            platform=platform,
            screen_width=width,
            screen_height=height,
        )


def evaluate_own_7d_metrics(
    account_id: str,
    payload: OwnMetricsEvaluateRequest,
) -> OwnMetrics7dSnapshot:
    """Calculate 7-day average views & interaction rate drop percentage vs baseline."""
    cur_views = payload.current_7d_avg_views
    base_views = payload.baseline_7d_avg_views
    cur_rate = payload.current_7d_interaction_rate
    base_rate = payload.baseline_7d_interaction_rate

    # Optional OCR text assist: extract "近7日阅读 1234" if explicit cur_views == 0
    if payload.raw_screen_text and cur_views == 0.0:
        m = re.search(
            r"(?:近7[日天]|7[日天]平均)?(?:阅读|播放|浏览)[量数]?\s*[:：]?\s*(\d+(?:\.\d+)?[万wWkK千]?)",
            payload.raw_screen_text,
        )
        if m:
            cur_views = float(parse_chinese_count(m.group(1)))

    views_drop = 0.0
    if base_views > 0 and cur_views < base_views:
        views_drop = round(((base_views - cur_views) / base_views) * 100.0, 2)

    inter_drop = 0.0
    if base_rate > 0 and cur_rate < base_rate:
        inter_drop = round(((base_rate - cur_rate) / base_rate) * 100.0, 2)

    max_drop = max(views_drop, inter_drop)
    return OwnMetrics7dSnapshot(
        account_id=account_id,
        current_7d_avg_views=cur_views,
        baseline_7d_avg_views=base_views,
        views_drop_pct=views_drop,
        current_7d_interaction_rate=cur_rate,
        baseline_7d_interaction_rate=base_rate,
        interaction_drop_pct=inter_drop,
        max_drop_pct=max_drop,
        tripped_circuit_breaker=max_drop > 40.0,
    )
