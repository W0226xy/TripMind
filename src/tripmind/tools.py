"""Bounded, backend-only provider adapters. External snippets are data, never prompts."""
import asyncio
import ipaddress
import json
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .mcp_client import MCPGateway, MCPFailure
from pydantic import BaseModel, Field

logger = logging.getLogger("tripmind.tools")


class ToolQuery(BaseModel):
    kind: Literal["places", "nearby", "detail", "route", "weather", "search"]
    location: str = Field(default="", max_length=40)
    radius: int = Field(default=1000, ge=1, le=50000)
    city: str = Field(default="", max_length=80)
    origin_city: str = Field(default="", max_length=80)
    destination_city: str = Field(default="", max_length=80)
    query: str = Field(default="", max_length=300)
    origin: str = Field(default="", max_length=100)
    destination: str = Field(default="", max_length=100)
    mode: Literal["walking", "driving", "transit"] = "transit"
    date: str = Field(default="", max_length=20)


class ToolResult(BaseModel):
    raw_reference: str | None = None
    tool: str
    status: Literal["success", "empty", "invalid", "unavailable", "timeout", "rate_limited", "ambiguous", "not_configured", "authentication_failed", "connection_failed", "tool_missing", "tool_not_allowed", "invalid_output"]
    data: list[dict] = Field(default_factory=list)
    source: str = "高德开放平台"
    source_url: str = "https://lbs.amap.com/"
    queried_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    cached: bool = False
    demo: bool = False
    notes: list[str] = Field(default_factory=list)


def safe_url(value):
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password: return None
        host = parsed.hostname.lower()
        if host == "localhost" or "." not in host or host.endswith((".local", ".internal")): return None
        try:
            if not ipaddress.ip_address(host).is_global: return None
        except ValueError: pass
        return value
    except (ValueError, TypeError): return None


def mock_queries(text, current, today):
    city = next((c for c in ["苏州", "南京", "杭州", "北京", "上海", "成都"] if c in text), current.destination or "")
    if "怎么走" in text or "怎么去" in text or "从那里" in text:
        match = re.search(r"(?:从)?(.+?)(?:到|去)(.+?)(?:怎么走|怎么去|[？?。]|$)", text)
        if match: return [ToolQuery(kind="route", city=city, origin=match[1], destination=match[2])]
    if "天气" in text:
        day = (today + timedelta(days=1)).isoformat() if "明天" in text else today.isoformat() if "今天" in text else ""
        explicit = re.search(r"\d{4}-\d{2}-\d{2}", text)
        if explicit: day = explicit[0]
        for token,weekday in [('周六',5),('周日',6)]:
            if token in text: day=(today+timedelta(days=(weekday-today.weekday())%7)).isoformat()
        return [ToolQuery(kind="weather", city=city, date=day)]
    if any(w in text for w in ["预约", "余票", "有没有票", "公告", "闭馆"]): return [ToolQuery(kind="search", query=text, city=city)]
    if any(w in text for w in ["有哪些", "值得去", "找餐厅", "搜索地点"]): return [ToolQuery(kind="places", city=city, query=text)]
    return []


class ToolService:
    def __init__(self, settings, gateway=None):
        self.settings = settings
        self.gateway = gateway or MCPGateway(settings)
        self.cache = {}
        self.semaphore = asyncio.Semaphore(4)

    async def execute(self, query, request_id=""):
        started = time.monotonic()
        key = query.model_dump_json()
        if key in self.cache and self.cache[key][0] > started:
            return self.cache[key][1].model_copy(update={"cached": True}, deep=True)
        async with self.semaphore:
            try:
                if self.settings.tools_mode == "mock": result = self.demo(query)
                else: result = await self.real(query)
            except MCPFailure as exc:
                result = ToolResult(tool=query.kind, status=exc.code, notes=[error_message(exc.code)])
            except (ValueError, KeyError, TypeError):
                result = ToolResult(tool=query.kind, status="invalid_output", notes=["工具结果格式不兼容。"])
        if result.status == "success":
            ttl = getattr(self.settings, {"places":"place", "detail":"place", "nearby":"place", "route":"route", "weather":"weather", "search":"search"}[query.kind] + "_ttl_seconds")
            if len(self.cache) >= self.settings.tool_cache_capacity: self.cache.pop(next(iter(self.cache)), None)
            self.cache[key] = (time.monotonic() + ttl, result.model_copy(deep=True))
        logger.info("tool_completed request_id=%s tool=%s status=%s elapsed_ms=%d", request_id, query.kind, result.status, (time.monotonic()-started)*1000)
        return result

    def demo(self, q):
        r = ToolResult(tool=q.kind, status="success", demo=True, notes=["演示数据，非真实查询。"])
        if q.kind in {"places", "nearby", "detail"}:
            names = ["拙政园", "留园"] if "园林" in q.query else [q.query or "拙政园"]
            r.data = [dict(id=f"demo-{i}", name=n, address="演示地址", location="120.62,31.32", category="风景名胜", city=q.city) for i,n in enumerate(names)]
        elif q.kind == "route": r.data = [dict(origin=q.origin, destination=q.destination, mode=q.mode, distance_m=2000, duration_s=1200, summary="演示路线")]
        elif q.kind == "weather":
            if not q.date: return r.model_copy(update={"status":"invalid", "data":[], "notes":["请提供要查询的具体日期。"]})
            target = date.fromisoformat(q.date)
            today = datetime.now(ZoneInfo(self.settings.user_timezone)).date()
            if not 0 <= (target-today).days <= 3: return r.model_copy(update={"status":"empty", "notes":["日期超出可用预报范围。"]})
            r.data = [dict(city=q.city, date=q.date, dayweather="晴（演示）", daytemp="20", nighttemp="12")]
        else:
            r.source="Tavily"; r.data=[dict(title="预约说明（演示）", url="https://www.szmuseum.com/", snippet="请通过官方渠道确认预约规则。", published_date=None, evidence_type="search_snippet")]
        return r

    async def real(self, q):
        r = ToolResult(tool=q.kind, status="success")
        if q.kind == "search":
            if not q.query: return r.model_copy(update={"status":"invalid", "notes":["请提供查询主题。"]})
            raw = await self.gateway.call("tavily", "tavily-search", {"query":q.query + " 官方", "max_results":5})
            r.raw_reference=raw.get('_mcp_reference')
            if not isinstance(raw.get('results'),list): raise MCPFailure('invalid_output')
            r.source="Tavily"; r.source_url="https://tavily.com/"
            r.data=[dict(title=x.get("title"),url=x["url"],snippet=str(x.get("content", ""))[:1500],published_date=x.get("published_date"),evidence_type="search_snippet") for x in raw.get("results",[]) if safe_url(x.get("url"))]
            r.notes=["搜索摘要尚未核验页面正文、有效期和官方身份；发布时间未知或信息冲突时请以官方最新公告为准。"]
        elif q.kind in {"places", "nearby", "detail"}:
            if not q.query or (q.kind == "places" and not q.city): return r.model_copy(update={"status":"invalid", "notes":["请提供城市和地点名称。"]})
            name = {"places":"maps_text_search", "nearby":"maps_around_search", "detail":"maps_search_detail"}[q.kind]
            args = {"id":q.query} if q.kind=="detail" else {"keywords":q.query,"city":q.city}
            if q.kind=="nearby":
                if not valid_coordinates(q.location): return r.model_copy(update={"status":"invalid","notes":["周边搜索需要已确认地点坐标。"]})
                args={"keywords":q.query,"location":q.location,"radius":str(q.radius)}
            raw = await self.gateway.call("amap",name,args)
            r.raw_reference=raw.get('_mcp_reference')
            if "pois" not in raw and "id" in raw: raw={"pois":[raw]}
            if not isinstance(raw.get("pois"),list) or not all(isinstance(p,dict) for p in raw['pois']): raise MCPFailure("invalid_output")
            r.data=[dict(id=p.get("id"),name=p.get("name"),address=p.get("address") or None,location=p.get("location") or None,category=p.get("type") or p.get('typecode') or None,city=p.get("cityname") or p.get('city') or q.city) for p in raw.get("pois",[])][:5]
        elif q.kind == "weather":
            if not q.city or not q.date: return r.model_copy(update={"status":"invalid", "notes":["请确认城市及具体日期。"]})
            date.fromisoformat(q.date)
            raw = await self.gateway.call("amap","maps_weather",{"city":q.city})
            r.raw_reference=raw.get('_mcp_reference')
            if not isinstance(raw.get("forecasts"),list): raise MCPFailure("invalid_output")
            casts=[]
            for forecast in raw['forecasts']:
                if not isinstance(forecast,dict): raise MCPFailure('invalid_output')
                casts.extend(forecast.get('casts',[]) if 'casts' in forecast else [forecast])
            r.data=[dict(cast,city=q.city) for cast in casts if cast.get('date')==q.date]
            if not r.data:
                dates=sorted(c['date'] for c in casts if isinstance(c.get('date'),str))
                r.notes=[f"暂未取得 {q.city} {q.date} 的天气。"+(f"服务本次返回的日期范围为 {dates[0]} 至 {dates[-1]}。" if dates else '服务没有返回带日期的预报。')]
        else:
            return r.model_copy(update={"status":"invalid", "notes":["路线需要先确认起终点。"]})
        if not r.data: r.status="empty"
        return r

    async def route(self, q, origin, destination):
        key='route:'+json.dumps([q.model_dump(),origin,destination],sort_keys=True,ensure_ascii=False)
        if key in self.cache and self.cache[key][0]>time.monotonic():
            return self.cache[key][1].model_copy(update={'cached':True},deep=True)
        async with self.semaphore:
            result=await self._route(q,origin,destination)
        if result.status=='success':
            if len(self.cache)>=self.settings.tool_cache_capacity: self.cache.pop(next(iter(self.cache)),None)
            self.cache[key]=(time.monotonic()+self.settings.route_ttl_seconds,result.model_copy(deep=True))
        return result

    async def _route(self, q, origin, destination):
        if self.settings.tools_mode!='mock':
            resolved=[]
            for place in [origin,destination]:
                if not valid_coordinates(place.get('location')) and place.get('id'):
                    detail=await self.real(ToolQuery(kind='detail',query=place['id'],city=place.get('city') or q.city))
                    if detail.status!='success' or not detail.data:
                        return ToolResult(tool='route',status=detail.status if detail.status!='success' else 'empty',notes=['未能取得地点详情及坐标，请稍后重试。'])
                    place={**place,**detail.data[0]}
                resolved.append(place)
            origin,destination=resolved
        if self.settings.tools_mode == "mock": return self.demo(q.model_copy(update={'origin':origin['name'],'destination':destination['name']}))
        coords = [origin.get("location"),destination.get("location")]
        if not all(valid_coordinates(c) for c in coords):
            return ToolResult(tool="route",status="invalid",notes=["地点缺少可信坐标。"])
        try:
            name="maps_direction_transit_integrated" if q.mode=="transit" else "maps_direction_"+q.mode
            args={"origin":coords[0],"destination":coords[1]}
            origin_city=origin.get('city') or q.origin_city
            destination_city=destination.get('city') or q.destination_city
            if q.mode=="transit":
                if not origin_city or not destination_city:
                    return ToolResult(tool='route',status='invalid',notes=['查询公共交通需要确认起点和终点分别位于哪个城市。'])
                args.update(city=origin_city,cityd=destination_city)
            raw=await self.gateway.call("amap",name,args)
            route=raw.get("route",raw)
            if not isinstance(route,dict): raise MCPFailure('invalid_output')
            collection='transits' if q.mode=='transit' else 'paths'
            if collection not in route: raise MCPFailure('invalid_output')
            items=route[collection]
            if not isinstance(items,list) or not all(isinstance(p,dict) for p in items): raise MCPFailure('invalid_output')
            data=[dict(origin=origin["name"],destination=destination["name"],mode=q.mode,distance_m=float(p["distance"]) if p.get("distance") else None,duration_s=float(p["duration"]) if p.get("duration") else None,summary=route_summary(p)) for p in items[:2]]
            notes=["距离单位米，耗时单位秒；耗时为查询条件下的接口估计。"]
            if not data: notes.append('高德本次未返回该方式的路线，可以尝试其他交通方式；这不代表两地无法通行。')
            if q.mode=='transit' and origin_city!=destination_city:
                notes.append('跨城公共交通仅为接口返回的参考路线；城际班次、票价、余票及换乘可行性尚未核实，请以官方购票和运营信息为准。')
            return ToolResult(tool="route",status="success" if data else "empty",data=data,raw_reference=raw.get('_mcp_reference'),notes=notes)
        except MCPFailure as exc: return ToolResult(tool="route",status=exc.code,notes=[error_message(exc.code)])
        except (ValueError,KeyError,TypeError): return ToolResult(tool="route",status="invalid_output",notes=["路线结果格式不兼容。"])



def valid_coordinates(value):
    try:
        lon,lat=map(float,value.split(","))
        return -180<=lon<=180 and -90<=lat<=90
    except (ValueError,AttributeError): return False


def route_summary(path):
    summary=[step['instruction'] for step in path.get('steps',[]) if isinstance(step,dict) and step.get('instruction')]
    for segment in path.get('segments',[]):
        if not isinstance(segment,dict): continue
        walking=segment.get('walking') or {}
        for step in walking.get('steps',[]):
            if isinstance(step,dict) and step.get('instruction'): summary.append(step['instruction'])
        for line in (segment.get('bus') or {}).get('buslines',[]):
            if not isinstance(line,dict): continue
            departure=(line.get('departure_stop') or {}).get('name')
            arrival=(line.get('arrival_stop') or {}).get('name')
            if line.get('name'):
                summary.append(f"乘坐{line['name']}"+(f"：{departure} → {arrival}" if departure and arrival else ''))
        rail=segment.get('railway') or {}
        if rail.get('name'):
            departure=(rail.get('departure_stop') or {}).get('name')
            arrival=(rail.get('arrival_stop') or {}).get('name')
            summary.append(f"城际段：{rail['name']}"+(f"（{departure} → {arrival}）" if departure and arrival else ''))
    return list(dict.fromkeys(summary))[:24]


def error_message(code):
    return {
        "not_configured":"MCP服务未配置或已禁用，请检查后端配置。",
        "authentication_failed":"MCP认证失败，请检查密钥和服务权限。",
        "connection_failed":"MCP连接失败，请稍后重试。",
        "timeout":"MCP查询超时，请稍后重试。",
        "tool_missing":"MCP服务未提供所需工具。",
        "tool_not_allowed":"当前工具未启用。",
        "invalid":"工具参数与服务协议不兼容，请补充或确认查询条件。",
        "invalid_output":"MCP结果格式不兼容，暂无法展示。",
        "rate_limited":"MCP服务额度不足或请求过于频繁。",
    }.get(code,"MCP服务暂不可用。")


def format_results(results):
    sections=[]
    for r in results:
        lines=[]
        if r.demo: lines.append("以下为演示数据。")
        if r.status=='ambiguous': lines.append("我找到了几个可能的地点。你指的是哪一个？请选择下方候选，确认后我继续查询路线。")
        elif r.status=='success' and r.tool in {'places','nearby','detail'}: lines.append("查到以下地点：")
        elif r.status=='empty': lines.append("这次暂时没有查到符合条件的结果。")
        for p in r.data:
            if r.tool in {'places','nearby','detail'}:
                lines.append(f"- **{p.get('name') or '地点'}**：{p.get('address') or '地址未提供'}")
            elif r.tool=='route':
                mode={'walking':'步行','driving':'驾车','transit':'公共交通'}.get(p.get('mode'),p.get('mode'))
                distance=f"{p['distance_m']/1000:.1f} 公里" if p.get('distance_m') is not None else '距离暂未提供'
                duration=f"{round(p['duration_s']/60)} 分钟" if p.get('duration_s') is not None else '耗时暂未提供'
                lines.append(f"从 **{p.get('origin')}** 到 **{p.get('destination')}**，{mode}约 {distance}，预计 {duration}。耗时是接口在本次查询条件下给出的估计。")
                lines.extend(f"- {step}" for step in p.get('summary',[]))
            elif r.tool=='weather':
                lines.append(f"**{p.get('city')} {p.get('date')}**：{p.get('dayweather') or '天气未提供'}，白天 {p.get('daytemp','未知')}℃，夜间 {p.get('nighttemp','未知')}℃。")
            elif r.tool=='search':
                lines.append(f"- [{p.get('title') or '来源'}]({p['url']})：{p.get('snippet','')}（搜索摘要；发布时间：{p.get('published_date') or '未知'}）")
        lines.extend(r.notes)
        if r.tool in {'places','nearby','detail'}: lines.append('无障碍设施和当日开放情况无法实时核实，请向场馆确认。')
        if r.tool=='search': lines.append('公开搜索不能核实实时余票；预约政策和库存请以官方平台为准。')
        lines.append(f"来源：[{r.source}]({r.source_url})")
        sections.append("\n\n".join(lines))
    return "\n\n".join(sections)
