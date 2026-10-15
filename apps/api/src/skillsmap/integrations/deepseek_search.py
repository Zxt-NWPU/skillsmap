"""Decode native Messages search blocks; never scrape links from model prose.

Wire reference: deepseek-ai/deepseek-harness, web-search-deepseek/src/provider.ts.
Search results and URL-matched citation excerpts are unverified external data.
"""
import hashlib

from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.source_urls import normalize_source_url

ENDPOINT = "https://api.deepseek.com/anthropic/v1/messages"


def invalid(message="DeepSeek未返回有效搜索结果，请检查搜索服务后重试"):
    return ApiFailure("JOB_FAILED", message, 502, True, stage="search", reason="invalid_output")


def parse_response(result, safe_url):
    if result.get("stop_reason") in ("max_tokens", "pause_turn", "tool_use"):
        raise invalid("DeepSeek搜索未完整结束，请缩小问题范围后重试")
    blocks = result.get("content")
    if not isinstance(blocks, list):
        raise invalid()
    results = [b for b in blocks if isinstance(b, dict) and b.get("type") == "web_search_tool_result"]
    if not results:
        raise invalid("DeepSeek没有执行可确认的联网搜索，请重试或关闭联网")
    uses = [b for b in blocks if isinstance(b, dict) and b.get("type") == "server_tool_use" and b.get("name") == "web_search"]
    if len(results) == len(uses) == 1 and results[0].get("tool_use_id") is not None and results[0].get("tool_use_id") != uses[0].get("id"):
        raise invalid("搜索结果关联不完整，我会继续使用已有资料")
    # max_uses is advisory on the compatible endpoint: one HTTP response can
    # contain several actual server searches. Validate their binding, then
    # combine the results instead of discarding an already completed request.
    if len(results) > 1 or len(uses) > 1:
        ids = [b.get("id") for b in uses]
        refs = [b.get("tool_use_id") for b in results]
        if (len(results) > 32 or len(results) != len(uses) or
                any(not isinstance(id, str) or not id for id in ids) or
                any(not isinstance(ref, str) or not ref for ref in refs) or
                len(set(ids)) != len(ids) or len(set(refs)) != len(refs) or set(refs) != set(ids)):
            raise invalid("搜索结果关联不完整，我会继续使用已有资料")
    snippets = {}
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") != "text":
            continue
        citations = block.get("citations", [])
        if not isinstance(citations, list):
            raise invalid()
        for citation in citations:
            if not isinstance(citation, dict):
                continue
            url = normalize_source_url(citation.get("url"))
            excerpt = citation.get("cited_text")
            if url is not None and safe_url(url) and isinstance(excerpt, str) and excerpt.strip() and url not in snippets:
                snippets[url] = excerpt.strip()[:3500]
    records, seen = [], set()
    contents, errors = [], []
    for block in results:
        content = block.get("content")
        if isinstance(content, dict) and content.get("type") == "web_search_tool_result_error":
            errors.append(content.get("error_code"))
            continue
        if not isinstance(content, list):
            raise invalid()
        contents.append(content)
    # Interleave batches so a full first batch doesn't hide the second batch.
    combined = [batch[i] for i in range(max((len(b) for b in contents), default=0))
                for batch in contents if i < len(batch)]
    for item in combined:
        if isinstance(item, dict) and item.get("type") == "web_search_tool_result_error":
            errors.append(item.get("error_code"))
            continue
        if not isinstance(item, dict) or item.get("type") != "web_search_result":
            continue
        url, title = normalize_source_url(item.get("url")), item.get("title")
        if url is None or not safe_url(url) or url in seen:
            continue
        from skillsmap.integrations.resource_metadata import resource_title
        title = resource_title(title) if title else "网页搜索结果"
        if title is None:continue
        seen.add(url)
        source = dict(source_id="deepseek-search-" + hashlib.sha256(url.encode()).hexdigest()[:24],
                      url=url, title=title, verification_status="unverified", checked_at=None)
        # A title is not a page excerpt; preserve links even when no citation text exists.
        excerpt = snippets.get(url, "仅返回标题与链接，未提供网页正文摘录。标题：" + title)
        records.append(dict(source_ref=source, text=excerpt))
        if len(records) == 5:
            break
    if errors and not records:
        if any(code in ("too_many_requests", "max_uses_exceeded") for code in errors):
            raise ApiFailure("RATE_LIMITED", "搜索暂时受限，已有内容已保留", 429,
                             stage="search", reason="quota")
        raise invalid("这次没有检索到可用资料，我会继续使用已有信息")
    if combined and not records:
        raise invalid("DeepSeek搜索未返回可用的安全来源，请调整问题后重试")
    usage = result.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    def tokens(name):
        value = usage.get(name)
        return value if type(value) is int and value >= 0 else None
    input_tokens = tokens("input_tokens")
    for name in ("cache_read_input_tokens", "cache_creation_input_tokens"):
        if name in usage:
            extra = tokens(name)
            input_tokens = input_tokens + extra if input_tokens is not None and extra is not None else None
    return records, dict(input_tokens=input_tokens, output_tokens=tokens("output_tokens"), model_calls=1,
                         native_search_uses=max(len(uses), len(results)))
