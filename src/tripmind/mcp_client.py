"""Official SDK transport; connections are task-scoped and always closed.

No provider business HTTP endpoints are called from this application.
"""
import asyncio
import json
import hashlib
import re
import logging
from datetime import timedelta
from urllib.parse import urlencode, urlsplit, urlunsplit, parse_qsl

from jsonschema import validate, ValidationError, SchemaError

ALLOWED = {
    'amap': {'maps_text_search','maps_around_search','maps_search_detail','maps_direction_walking','maps_direction_driving','maps_direction_transit_integrated','maps_weather'},
    'tavily': {'tavily-search'},
}


class SecretFilter(logging.Filter):
    def __init__(self,settings):
        super().__init__()
        self.secrets=[v for v in [settings.amap_api_key,settings.tavily_api_key] if v]
    def clean(self,text):
        for secret in self.secrets: text=text.replace(secret,'[redacted]')
        return re.sub(r'(https?://[^\s"<>]+)\?[^\s"<>]+',r'\1?[redacted]',text)
    def filter(self,record):
        record.msg=self.clean(record.getMessage()); record.args=()
        if record.exc_info:
            # Library tracebacks may contain authenticated endpoint URLs.
            record.exc_info=None; record.exc_text=None
        return True


class MCPFailure(Exception):
    def __init__(self, code):
        self.code=code
        super().__init__(code)


def classify(exc):
    if isinstance(exc, MCPFailure): return exc.code
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)): return 'timeout'
    if getattr(getattr(exc,'response',None),'status_code',None) in {401,403}: return 'authentication_failed'
    if getattr(getattr(exc,'response',None),'status_code',None)==429: return 'rate_limited'
    if isinstance(exc,BaseExceptionGroup):
        codes=[classify(e) for e in exc.exceptions]
        return next((c for c in codes if c!='connection_failed'),'connection_failed')
    return 'connection_failed'


class MCPGateway:
    def __init__(self, settings, connector=None):
        self.settings=settings
        self.connector=connector or self.connect

    def configuration(self, provider):
        s=self.settings
        if not getattr(s,provider+'_mcp_enabled'): raise MCPFailure('not_configured')
        url=getattr(s,provider+'_mcp_url')
        key=getattr(s,provider+'_api_key')
        if not url or not key: raise MCPFailure('not_configured')
        parts=urlsplit(url)
        if parts.scheme!='https' or not parts.netloc or parts.username or parts.password or parts.query or parts.fragment:
            raise MCPFailure('invalid')
        headers={}
        if provider=='amap':
            url=urlunsplit((parts.scheme,parts.netloc,parts.path,urlencode({'key':key}),''))
        else: headers={'Authorization':'Bearer '+key}
        return url,headers,getattr(s,provider+'_mcp_transport')

    def connect(self, provider):
        from contextlib import asynccontextmanager
        from mcp import ClientSession
        from mcp.client.sse import sse_client
        from mcp.client.streamable_http import streamablehttp_client
        @asynccontextmanager
        async def opened():
            url,headers,transport=self.configuration(provider)
            timeout=self.settings.tool_timeout_seconds
            manager=(sse_client(url,headers=headers,timeout=timeout,sse_read_timeout=timeout) if transport=='sse' else streamablehttp_client(url,headers=headers,timeout=timedelta(seconds=timeout),sse_read_timeout=timedelta(seconds=timeout)))
            async with manager as streams:
                async with ClientSession(streams[0],streams[1],read_timeout_seconds=timedelta(seconds=timeout)) as session:
                    await session.initialize()
                    yield session
        return opened()

    async def call(self,provider,name,arguments):
        if name not in ALLOWED.get(provider,set()): raise MCPFailure('tool_not_allowed')
        for attempt in range(2):
            try:
                async with asyncio.timeout(self.settings.tool_timeout_seconds):
                    async with self.connector(provider) as session:
                        catalog={}
                        cursor=None
                        for _ in range(4):
                            page=await session.list_tools(**({'cursor':cursor} if cursor else {}))
                            catalog.update({t.name:t for t in page.tools if t.name in ALLOWED[provider]})
                            cursor=page.nextCursor
                            if not cursor: break
                        if name not in catalog: raise MCPFailure('tool_missing')
                        try: validate(arguments,catalog[name].inputSchema)
                        except (ValidationError,SchemaError): raise MCPFailure('invalid') from None
                        result=await session.call_tool(name,arguments)
                        if result.isError: raise MCPFailure('unavailable')
                        data=getattr(result,'structuredContent',None)
                        if data is None:
                            chunks=[c.text for c in result.content if c.type=='text']
                            if sum(map(len,chunks))>200_000: raise MCPFailure('invalid_output')
                            try: data=json.loads('\n'.join(chunks))
                            except (ValueError,TypeError): raise MCPFailure('invalid_output') from None
                        if not isinstance(data,dict): raise MCPFailure('invalid_output')
                        # Some MCP servers wrap their JSON result in a data member.
                        if isinstance(data.get('data'),dict): data=data['data']
                        encoded=SecretFilter(self.settings).clean(json.dumps(data,ensure_ascii=False))
                        if len(encoded)>200_000: raise MCPFailure('invalid_output')
                        data=json.loads(encoded)
                        data['_mcp_reference']=provider+':'+name+':'+hashlib.sha256(encoded.encode()).hexdigest()[:16]
                        return data
            except Exception as exc:
                code=classify(exc)
                logging.getLogger('tripmind.mcp').warning('mcp_call_failed provider=%s tool=%s error_type=%s attempt=%d',provider,name,code,attempt+1)
                if code not in {'connection_failed','timeout'} or attempt: raise MCPFailure(code) from None
        raise MCPFailure('connection_failed')
