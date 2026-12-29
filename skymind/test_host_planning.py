import json
import unittest
from unittest.mock import AsyncMock, patch
from mission_host import language_round, model_tool_summary


class HostPlanningTests(unittest.IsolatedAsyncioTestCase):
    async def round(self,text):
        tools=[{'function':{'name':name}} for name in ('get_context','preview_mission','submit_mission')]
        messages=[{'role':'assistant','tool_calls':[{'id':'p','function':{'name':'preview_mission','arguments':'{}'}}]},
                  {'role':'assistant','content':'预览已生成'}]
        async def reply(_,name,args):
            if name=='preview_mission': return {'valid':True,'plan_id':'plan_test'}
            if name=='get_context': return {'active_mission':None}
            if name=='submit_mission': return {'status':'WAITING_CONFIRMATION','mission_id':'mission_test'}
        with patch('mission_host.llm_request',side_effect=messages),patch('mission_host.call',side_effect=reply) as f:
            await language_round(None,tools,[],text)
            return [x.args[1] for x in f.await_args_list]

    async def test_explicit_nonexecuting_submit(self):
        self.assertEqual(await self.round('请生成预览并提交等待确认'),['preview_mission','get_context','submit_mission'])

    async def test_preview_only(self):
        self.assertEqual(await self.round('只预览不要提交'),['preview_mission'])

    def test_summary_keeps_actions_and_path_count(self):
        data={'steps':[{'action':'trace','path':[[0,0],[1,1]]}],'valid':True}
        self.assertEqual(model_tool_summary(data)['steps'][0],
                         {'action':'trace','path':{'samples':2,'start':[0,0],'end':[1,1]}})
        self.assertEqual(data['steps'][0]['path'],[[0,0],[1,1]])
