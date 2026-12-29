"""Actual MCP SDK stdio server, with exactly five public tools."""
import argparse
import json
import asyncio
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent
from mission import MissionManager, TOOLS

async def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend',choices=['mock','gazebo','px4_nav'],default='mock')
    parser.add_argument('--backend-python')
    parser.add_argument('--operator-dir')
    parser.add_argument('--drawing','--drawing-file',dest='drawing')
    parser.add_argument('--gesture',action='store_true',help='Enable local operator gesture channel')
    args=parser.parse_args()
    manager_type,tools=MissionManager,TOOLS
    if args.backend=='px4_nav':
        from px4_nav import NavManager,NAV_TOOLS
        manager_type,tools=NavManager,NAV_TOOLS
    manager=manager_type(args.backend,args.backend_python,args.operator_dir,args.drawing,gesture_enabled=args.gesture)
    server=Server('skymind-simulation')

    @server.list_tools()
    async def list_tools():
        return [Tool(**t) for t in tools]

    @server.call_tool()
    async def call_tool(name,arguments):
        try:
            value=manager.call(name,arguments)
            return [TextContent(type='text',text=json.dumps(value,ensure_ascii=False))]
        except Exception as e:
            return [TextContent(type='text',text=json.dumps({'error':str(e)},ensure_ascii=False))]

    try:
        async with stdio_server() as (r,w):
            await server.run(r,w,server.create_initialization_options())
    finally:
        manager.close()

if __name__=='__main__':
    asyncio.run(main())
