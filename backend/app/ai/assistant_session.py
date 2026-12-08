"""A single task owns the SDK contexts for the complete assistant lifespan."""
import asyncio
import logging

from app.mcp.client import MCPClient
from app.mcp.contracts import Failure, ToolError

logger = logging.getLogger(__name__)


class AssistantSession:
    def __init__(self, settings):
        self.settings = settings
        self.task = None
        self.ready = False
        self.queue = asyncio.Queue(maxsize=1)

    async def _own(self, initialized):
        current = None
        try:
            async with MCPClient(self.settings) as client:
                tools = await client.list_tools()
                self.ready = True
                initialized.set_result([t.name for t in tools])
                while True:
                    request = await self.queue.get()
                    if request is None:
                        break
                    name, args, current = request
                    if current.cancelled():
                        continue
                    try:
                        result = await client.call_tool(name,args)
                        if not current.done():
                            current.set_result(result)
                    except Failure as exc:
                        disconnected = exc.code in {ToolError.SESSION_UNAVAILABLE,ToolError.PROTOCOL_ERROR}
                        if disconnected:
                            self.ready = False
                        if not current.done():
                            current.set_exception(exc)
                        if disconnected:
                            break
        except Exception as exc:
            logger.warning("MCP session ended during %s (%s)", "runtime/cleanup" if initialized.done()
                           else "initialization",type(exc).__name__)
            if not initialized.done():
                initialized.set_exception(Failure(ToolError.SESSION_UNAVAILABLE))
        finally:
            self.ready = False
            if not initialized.done():
                initialized.set_exception(Failure(ToolError.SESSION_UNAVAILABLE))
            if current is not None and not current.done():
                current.set_exception(Failure(ToolError.SESSION_UNAVAILABLE))
            while not self.queue.empty():
                request = self.queue.get_nowait()
                if request is None:
                    continue
                _, _, pending = request
                if not pending.done():
                    pending.set_exception(Failure(ToolError.SESSION_UNAVAILABLE))

    async def start(self):
        if self.task and not self.task.done() and self.initialized.done() and not self.ready:
            await asyncio.shield(self.task)
        if self.task is None or self.task.done():
            self.initialized = asyncio.get_running_loop().create_future()
            self.task = asyncio.create_task(self._own(self.initialized))
        return await asyncio.shield(self.initialized)

    async def call_tool(self,name,args):
        await self.start()
        if not self.ready:
            raise Failure(ToolError.SESSION_UNAVAILABLE)
        pending = asyncio.get_running_loop().create_future()
        await self.queue.put((name,args,pending))
        return await pending

    async def close(self):
        if self.task is not None:
            if not self.task.done():
                try:
                    async with asyncio.timeout(6):
                        await self.queue.put(None)
                        await asyncio.shield(self.task)
                except TimeoutError:
                    self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
