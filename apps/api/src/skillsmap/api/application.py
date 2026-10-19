import json
import math
from contextlib import asynccontextmanager
from threading import Event, Thread
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool
from skillsmap.core.config import Settings
from skillsmap.core.errors import ApiFailure, new_id, failure_handler
from skillsmap.core.contracts import validate
from skillsmap.core.security import (
    current_session,
    issue,
    auth_view,
    rate_limit,
    verify_password,
    passwords,
    DUMMY,
    COOKIE,
    digest,
)
from skillsmap.models.entities import (
    User,
    SessionToken,
    Goal,
    GraphVersion,
    Patch,
    LearnerEvent,
    View,
    Job,
    GoalConversation,
    RulePractice,
    FormalCheck,
    CapabilityTransfer,
)
from skillsmap.repositories.database import Database, owned_goal
from skillsmap.services.business import BusinessService
from skillsmap.services.graph_service import (
    idempotent,
    goal_payload,
    current_graph,
    default_view,
)
from skillsmap.services.jobs import worker_loop, job_payload, cancel_job
from skillsmap.integrations.algorithm_adapter import create_adapter
from skillsmap.services.goal_conversations import GoalConversationService, owned_conversation
from skillsmap.services import rule_practice
from skillsmap.services import formal_checks, capability_transfers
from skillsmap.services.graph_service import replay_idempotent
from skillsmap.services.candidate_reviews import patch_payload, public_summary
from skillsmap.services.candidate_reviews import (
    build_independent_review_dependencies,
    independent_review_configuration,
)
from skillsmap.services.bounded_agent_conversations import AgentService

from skillsmap.integrations.ai_provider import AIRuntime, AIRequestCancelled
from skillsmap.services.ai_service import AIService, reply_to_request
from skillsmap.services.agent_conversations import AgentConversationService, owned as owned_agent, view as agent_view


async def body(request, definition, max_bytes=262144):
    try:
        raw = await request.body()
        if len(raw) > max_bytes:
            raise ValueError()
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise ValueError()

        def reject(value):
            raise ValueError()

        value = json.loads(raw, parse_constant=reject)
    except (ValueError, UnicodeError, RecursionError):
        raise ApiFailure("VALIDATION_FAILED", "请提交有效的JSON请求")

    def finite(item):
        if isinstance(item, float) and not math.isfinite(item):
            raise ApiFailure("VALIDATION_FAILED", "数值须为有限值")
        if isinstance(item, dict):
            for child in item.values():
                finite(child)
        elif isinstance(item, list):
            for child in item:
                finite(child)

    finite(value)
    validate(value, definition)
    return value


def create_app(settings=None, *, review_dependencies=None):
    settings = settings or Settings.environment()
    from skillsmap.services.candidate_reviews import configured_human_review
    manual_review_dependencies = configured_human_review(settings)
    ai_runtime = AIRuntime(settings)
    resolved_review_dependencies = review_dependencies
    if resolved_review_dependencies is None:
        resolved_review_dependencies = build_independent_review_dependencies(settings, ai_runtime) or manual_review_dependencies
    if manual_review_dependencies is None and resolved_review_dependencies and resolved_review_dependencies.trusted_identity.get("kind") == "human":
        manual_review_dependencies = resolved_review_dependencies
    review_status = independent_review_configuration(settings)
    if review_dependencies is not None:
        review_status = {"status": "configured", "reason": "server_injected"}
    review_dependencies = resolved_review_dependencies
    db = Database(settings.database_url)
    service = BusinessService(settings, resolved_review_dependencies)
    conversations = GoalConversationService(settings)
    agents = AgentService(settings, service)
    if settings.algorithm_mode != "not_configured":
        create_adapter(settings.algorithm_mode, enable_mock=settings.enable_mock, settings=settings)

    @asynccontextmanager
    async def lifespan(app):
        # Migrations are explicit; do not create schema silently.
        with db.transaction() as s:
            s.execute(select(User).limit(1))
        stop = Event()
        thread = None
        if settings.run_worker:
            thread = Thread(target=worker_loop, args=(db, stop, settings, review_dependencies,app.state.agent), daemon=True)
            thread.start()
        yield
        stop.set()
        if thread:
            thread.join(3)
        db.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.db = db
    app.state.settings = settings
    app.state.ai = AIService(ai_runtime)
    app.state.review_dependencies = resolved_review_dependencies
    app.state.independent_review_configuration = review_status
    app.state.agent = AgentConversationService(settings,app.state.ai.runtime,db)
    app.add_exception_handler(ApiFailure, failure_handler)

    @app.exception_handler(RequestValidationError)
    async def request_validation_error(request, error):
        return await failure_handler(
            request, ApiFailure("VALIDATION_FAILED", "请求参数不符合接口要求")
        )

    @app.exception_handler(IntegrityError)
    async def integrity_error(request, error):
        return await failure_handler(
            request, ApiFailure("VERSION_CONFLICT", "数据已改变，请刷新后重试", 409)
        )

    @app.middleware("http")
    async def trace(request, call_next):
        request.state.request_id = new_id()
        if settings.production:
            from skillsmap.core.cloud_deployment import proxy_client
            if not proxy_client(request, settings):
                return await failure_handler(request, ApiFailure("FORBIDDEN", "请通过网站入口访问", 403))
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/v1/health")
    def health():
        with db.transaction() as s:
            s.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "storage": db.engine.dialect.name,
            "algorithm_mode": settings.algorithm_mode,
        }

    @app.get("/api/v1/auth/session")
    def session_view(request: Request, response: Response):
        with db.transaction() as s:
            row = s.get(SessionToken, digest(request.cookies.get(COOKIE, "")))
            import time

            if row is None or row.expires_at < time.time():
                row = issue(s, response, settings)
            return auth_view(s, row, settings)

    @app.post("/api/v1/auth/{action}")
    async def auth_action(action: str, request: Request, response: Response):
        if action not in ("register", "login", "logout"):
            raise ApiFailure("NOT_FOUND", "找不到操作", 404)
        if action != "logout":
            rate_limit(db, request)
        credentials = await body(request, "Credentials") if action != "logout" else None
        with db.transaction() as s:
            row = current_session(s, request, settings, True, False)
            if action == "logout":
                s.delete(row)
                response.delete_cookie(COOKIE, path="/")
                return {"logged_out": True}
            username = credentials["username"].casefold()
            user = s.scalar(select(User).where(User.username == username))
            if action == "register":
                if user:
                    raise ApiFailure("USERNAME_UNAVAILABLE", "账号名称不可用", 409)
                user = User(
                    id=new_id(),
                    username=username,
                    password_hash=passwords.hash(credentials["password"]),
                )
                s.add(user)
                s.flush()
            elif not verify_password(
                user.password_hash if user else DUMMY, credentials["password"]
            ):
                raise ApiFailure("UNAUTHENTICATED", "账号或密码不正确", 401)
            s.delete(row)
            new = issue(s, response, settings, user.id)
            return auth_view(s, new, settings)

    def user(s, request, write=False):
        return current_session(s, request, settings, write).user_id

    @app.get("/api/v1/ai/status")
    def ai_status():
        result = app.state.ai.runtime.status()
        result["agent_mode"] = "live" if result["text_ready"] else (
            "unavailable" if settings.ai_provider=="deepseek" and settings.ai_enabled and not result["calls_allowed"] else "offline")
        validate(result, "AIStatus")
        return result

    @app.post("/api/v1/ai/chat")
    async def ai_chat(request: Request):
        # Guests use an issued session too. Account context is loaded only
        # from the authorized database snapshot; no owner ID is accepted.
        with db.transaction() as s:
            session = current_session(s, request, settings, True, False)
            owner = session.user_id
        value = await body(request, "AIChatRequest", max_bytes=3_000_000)
        context = value["context"] or {}
        if value["goal_id"] is not None:
            if owner is None:
                raise ApiFailure("UNAUTHENTICATED", "账号学习上下文需要登录", 401)
            with db.transaction() as s:
                goal = owned_goal(s, owner, value["goal_id"])
                context = dict(topic=goal.spec["title"], goal=goal.spec)
                if value["node_id"] is not None:
                    graph = current_graph(s, goal)
                    node = next((n for n in (graph or {}).get("nodes", []) if n["node_id"] == value["node_id"]), None)
                    if node is None:
                        raise ApiFailure("NOT_FOUND", "找不到当前目标中的节点", 404)
                    context["node"] = node
                    context["topic"] = node["title"]
        elif value["node_id"] is not None:
            raise ApiFailure("VALIDATION_FAILED", "账号节点必须同时指定所属目标")
        if 'text/event-stream' in request.headers.get('accept', ''):
            from skillsmap.services.ai_chat_stream import stream_reply
            return stream_reply(request, app.state.ai, value, context)
        try:
            result = await reply_to_request(request, app.state.ai, value, context)
        except AIRequestCancelled:
            return Response(status_code=499)
        validate(result, "AIChatResponse")
        return result

    async def mutate(request, definition, operation, action, status=200):
        value = await body(request, definition)
        with db.transaction() as s:
            owner = user(s, request, True)
            result = idempotent(
                s,
                owner,
                operation,
                request.headers.get("idempotency-key"),
                value,
                lambda: action(s, owner, value),
            )
            return JSONResponse(result, status_code=status)

    @app.get("/api/v1/agent-conversations")
    def agent_list(request: Request,goal_id: str | None=None,unbound: bool=False):
        from skillsmap.models.entities import AgentConversation
        with db.transaction() as s:
            owner=user(s,request)
            query=select(AgentConversation).where(AgentConversation.owner_id==owner)
            if goal_id:
                owned_goal(s,owner,goal_id)
                query=query.where(AgentConversation.goal_id==goal_id)
            elif unbound:query=query.where(AgentConversation.goal_id.is_(None))
            return [agent_view(s,row) for row in s.scalars(query.order_by(AgentConversation.updated_at.desc()).limit(60)) if not row.data.get("archived")][:30]

    @app.post("/api/v1/agent-conversations")
    async def agent_start(request: Request):
        return await mutate(request,"AgentConversationStart","POST /agent-conversations",app.state.agent.start,201)

    @app.get("/api/v1/memories")
    def memory_list(request: Request,q: str='',tag: str='',before: str | None=None,limit: int=50,paged: bool=False):
        from skillsmap.services.personal_memory import list_memories,memory_page
        with db.transaction() as s:
            owner=user(s,request)
            return memory_page(s,owner,q[:500],tag[:80],before,limit) if paged else list_memories(s,owner,q[:500],tag[:80])

    @app.delete("/api/v1/memories/{memory_id}")
    async def memory_delete(memory_id: str,request: Request):
        from skillsmap.services.personal_memory import delete
        return await mutate(request,'MemoryDeleteRequest',f'DELETE /memories/{memory_id}',lambda s,owner,value:delete(s,owner,memory_id,value))

    @app.get("/api/v1/agent-conversations/catalog")
    def agent_catalog(request: Request,q: str='',filter: str='all',goal_id: str='',before: str | None=None,limit: int=50,paged: bool=False):
        from skillsmap.models.entities import AgentConversation,AgentRun
        from skillsmap.services.collection_pages import page
        if filter not in ('all','active','archived','goal'):raise ApiFailure('VALIDATION_FAILED','对话筛选无效')
        q=q[:500]
        with db.transaction() as s:
            owner=user(s,request)
            active=set(s.scalars(select(AgentRun.conversation_id).where(AgentRun.owner_id==owner,AgentRun.status=='running')))
            def convert(row):
                messages=row.data.get('messages',[])
                value=dict(conversation_id=row.id,goal_id=row.goal_id,conversation_version=row.version,title=row.data['title'][:200],updated_at=row.updated_at,archived=bool(row.data.get('archived')),message_count=len(messages),preview=messages[-1]['content'][:200] if messages else '',running=row.id in active)
                validate(value,'ConversationSummary');return value
            def matches(row):
                archived=bool(row.data.get('archived'))
                text=row.data['title']+' '+' '.join(m['content'] for m in row.data.get('messages',[]))
                return (not q.strip() or q.strip().casefold() in text.casefold()) and (filter=='all' or
                    filter=='archived' and archived or filter in ('active','goal') and not archived and (filter!='goal' or row.goal_id==goal_id))
            rows=s.scalars(select(AgentConversation).where(AgentConversation.owner_id==owner)
                .order_by(AgentConversation.updated_at.desc(),AgentConversation.id.desc()).execution_options(yield_per=100))
            result=page(rows,convert,matches,scope=owner+'\0thread\0'+q[:500]+'\0'+filter+'\0'+goal_id,before=before,limit=limit if paged else 100)
            return result if paged else result['items']

    @app.patch("/api/v1/agent-conversations/{conversation_id}")
    async def agent_manage(conversation_id: str,request: Request):
        return await mutate(request,'ConversationManageRequest',f'PATCH /agent-conversations/{conversation_id}',lambda s,owner,value:app.state.agent.manage(s,owner,conversation_id,value))

    @app.get("/api/v1/agent-conversations/{conversation_id}")
    def agent_get(conversation_id: str,request: Request):
        with db.transaction() as s:return agent_view(s,owned_agent(s,user(s,request),conversation_id))

    @app.get("/api/v1/agent-conversations/{conversation_id}/messages")
    def agent_history(conversation_id: str,request: Request,before: str | None=None,limit: int=60):
        if not 1<=limit<=120:raise ApiFailure('VALIDATION_FAILED','对话分页数量不合法')
        with db.transaction() as s:
            result=agent_view(s,owned_agent(s,user(s,request),conversation_id),before,limit)
            return dict(items=result['messages'],next_cursor=result.get('history_before'),total=result.get('message_count',len(result['messages'])))

    @app.get("/api/v1/agent-runs/{run_id}/events")
    async def agent_events(run_id: str,request: Request,after: str=''):
        from skillsmap.services.agent_events import snapshot,stream
        with db.transaction() as s:owner=user(s,request)
        snapshot(db,owner,run_id)
        return StreamingResponse(stream(db,owner,run_id,request,request.headers.get('last-event-id',after)[:64]),
            media_type='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})

    @app.post("/api/v1/agent-runs/{run_id}/stop")
    async def agent_stop(run_id: str,request: Request):
        return await mutate(request,"EmptyRequest",f"POST /agent-runs/{run_id}/stop",
            lambda s,owner,value:app.state.agent.terminate(s,owner,run_id))

    @app.post("/api/v1/agent-conversations/{conversation_id}/actions/{action_id}/record-learning")
    async def agent_record_learning(conversation_id: str,action_id: str,request: Request):
        return await mutate(request,"SelfReportRequest",f"POST /agent-conversations/{conversation_id}/actions/{action_id}/record-learning",
            lambda s,owner,value:app.state.agent.record_learning(s,owner,conversation_id,action_id,value))

    @app.post("/api/v1/agent-conversations/{conversation_id}/actions/{action_id}/dismiss")
    async def agent_dismiss_action(conversation_id: str,action_id: str,request: Request):
        return await mutate(request,"EmptyRequest",f"POST /agent-conversations/{conversation_id}/actions/{action_id}/dismiss",
            lambda s,owner,value:app.state.agent.dismiss_action(s,owner,conversation_id,action_id,value))

    @app.post("/api/v1/agent-conversations/{conversation_id}/messages")
    async def agent_message(conversation_id: str,request: Request):
        value=await body(request,"AgentMessageRequest",max_bytes=3_000_000)
        with db.transaction() as s:
            owner=user(s,request,True)
            snapshot,replay=app.state.agent.begin(s,owner,conversation_id,value,request.headers.get("idempotency-key"))
        if replay is not None:return replay
        if value.get('background'):
            with db.transaction() as s:return JSONResponse(agent_view(s,owned_agent(s,owner,conversation_id)),status_code=202)
        try:
            result=await reply_to_request(request,app.state.agent,snapshot,{})
            prepared=await run_in_threadpool(app.state.agent.prepare_goal,db,snapshot,result)
            with db.transaction() as s:
                if user(s,request,True)!=owner:raise ApiFailure("UNAUTHENTICATED","请重新登录",401)
                return app.state.agent.finish(s,owner,snapshot,result,prepared)
        except AIRequestCancelled:
            with db.transaction() as s:app.state.agent.terminate(s,owner,snapshot["run_id"])
            return Response(status_code=499)
        except Exception as error:
            failure=error if isinstance(error,ApiFailure) else ApiFailure("JOB_FAILED","对话处理失败，请恢复后继续",503,True)
            with db.transaction() as s:app.state.agent.terminate(s,owner,snapshot["run_id"],"failed",failure.message)
            raise failure

    @app.get("/api/v1/goals/{goal_id}/learning-workspace")
    def learning_workspace(goal_id: str,request: Request,node_id: str | None=None):
        from skillsmap.services.learning_workspace import learning_context
        with db.transaction() as s:return learning_context(s,user(s,request),goal_id,node_id,settings)

    @app.get("/api/v1/rule-practices/catalog")
    def rule_catalog():
        return rule_practice.catalog()

    @app.get("/api/v1/goals/{goal_id}/evidence-next-step")
    def evidence_next_step(goal_id: str, node_id: str, request: Request):
        from skillsmap.services.agent_evidence import suggestion
        with db.transaction() as s:
            return suggestion(s,user(s,request),goal_id,node_id,settings)

    @app.get('/api/v1/goals/{goal_id}/wiki')
    def private_wiki(goal_id: str,request: Request,query: str='',offset: int=0,limit: int=40):
        from skillsmap.services.private_wiki import read
        if offset<0 or not 1<=limit<=100 or len(query)>500:
            raise ApiFailure('VALIDATION_FAILED','知识库分页参数无效')
        with db.transaction() as s:return read(s,user(s,request),goal_id,query,offset,limit)

    @app.post('/api/v1/goals/{goal_id}/wiki/commands')
    async def private_wiki_commands(goal_id: str,request: Request):
        from skillsmap.services.private_wiki import commit
        return await mutate(request,'PrivateWikiCommandRequest',f'POST /goals/{goal_id}/wiki/commands',
            lambda s,u,b:commit(s,u,goal_id,b))

    @app.post("/api/v1/goals/{goal_id}/evidence-next-step/start")
    async def evidence_next_step_start(goal_id: str, request: Request):
        from skillsmap.services.agent_evidence import start
        return await mutate(request,'EvidenceNextStepStartRequest',f'POST /goals/{goal_id}/evidence-next-step/start',
            lambda s,u,b:start(s,u,goal_id,b,settings),201)

    @app.post("/api/v1/checks")
    async def check_start(request: Request):
        return await mutate(request, "CheckRequest", "POST /checks",
            lambda s,u,b: formal_checks.start(s,u,b,settings)["check"], 201)

    @app.post("/api/v1/checks/custom")
    async def check_custom(request: Request):
        return await mutate(request, "CheckRequest", "POST /checks/custom",
            lambda s,u,b: formal_checks.start(s,u,b,settings,custom=True), 201)

    @app.get("/api/v1/checks")
    def check_history(request: Request, goal_id: str | None = None):
        with db.transaction() as s:
            owner=user(s,request)
            from sqlalchemy import or_
            query=select(FormalCheck).where(or_(FormalCheck.owner_id==owner,FormalCheck.observer_id==owner))
            if goal_id is not None:
                query=query.where(FormalCheck.goal_id==goal_id)
            rows=s.scalars(query.order_by(FormalCheck.updated_at.desc(),FormalCheck.id).limit(1001)).all()
            if len(rows)>1000:raise ApiFailure("VALIDATION_FAILED","检查记录过多，请按目标查询")
            result=[]
            for row in rows:
                if row.owner_id!=owner:
                    try:formal_checks.owned(s,owner,row.id,settings,observer=True)
                    except ApiFailure:continue
                result.append(formal_checks.view(row,owner))
            return result

    @app.get("/api/v1/checks/{check_id}")
    def check_view(check_id: str, request: Request):
        with db.transaction() as s:
            owner=user(s,request)
            return formal_checks.view(formal_checks.owned(s,owner,check_id,settings),owner)

    @app.post("/api/v1/checks/{check_id}/answers")
    async def check_answer(check_id: str, request: Request):
        return await mutate(request,"AnswerRequest",f"POST /checks/{check_id}/answers",
            lambda s,u,b: formal_checks.answer(s,u,check_id,b,settings),201)

    @app.post("/api/v1/checks/{check_id}/decline")
    async def check_decline(check_id: str, request: Request):
        return await mutate(request,"EmptyRequest",f"POST /checks/{check_id}/decline",
            lambda s,u,b: formal_checks.decline(s,u,check_id,settings))

    @app.post("/api/v1/checks/{check_id}/question")
    async def check_question(check_id: str, request: Request):
        return await mutate(request,"CheckQuestionSubmit",f"POST /checks/{check_id}/question",
            lambda s,u,b: formal_checks.question(s,u,check_id,b,settings))

    @app.post("/api/v1/checks/{check_id}/review")
    async def check_review(check_id: str, request: Request):
        return await mutate(request,"CheckReviewSubmit",f"POST /checks/{check_id}/review",
            lambda s,u,b: formal_checks.review(s,u,check_id,b,settings))

    @app.get("/api/v1/capability-transfers")
    def transfer_history(request: Request):
        with db.transaction() as s:
            owner=user(s,request)
            rows=s.scalars(select(CapabilityTransfer).where(CapabilityTransfer.owner_id==owner)
                .order_by(CapabilityTransfer.updated_at.desc(),CapabilityTransfer.id).limit(1001)).all()
            if len(rows)>1000:raise ApiFailure("VALIDATION_FAILED","映射记录过多，请撤销不用的映射")
            return [capability_transfers.view(row) for row in rows]

    @app.post("/api/v1/capability-transfers")
    async def transfer_start(request: Request):
        return await mutate(request,"CapabilityTransferStart","POST /capability-transfers",capability_transfers.start,201)

    @app.post("/api/v1/capability-transfers/{transfer_id}/revoke")
    async def transfer_revoke(transfer_id: str, request: Request):
        return await mutate(request,"EmptyRequest",f"POST /capability-transfers/{transfer_id}/revoke",
            lambda s,u,b: capability_transfers.revoke(s,u,transfer_id))

    @app.post("/api/v1/capability-transfers/{transfer_id}/review")
    async def transfer_review(transfer_id: str, request: Request):
        return await mutate(request,"CapabilityTransferReview",f"POST /capability-transfers/{transfer_id}/review",
            lambda s,u,b: capability_transfers.review(s,u,transfer_id,b,settings))

    @app.get("/api/v1/rule-practices")
    def rule_history(request: Request, goal_id: str | None = None):
        with db.transaction() as s:
            owner = user(s, request)
            query = select(RulePractice).where(RulePractice.owner_id == owner)
            if goal_id is not None:
                owned_goal(s, owner, goal_id)
                query = query.where(RulePractice.goal_id == goal_id)
            return [rule_practice.view(row) for row in s.scalars(query.order_by(RulePractice.updated_at.desc(), RulePractice.id.desc()).limit(20))]

    @app.get("/api/v1/rule-practices/{practice_id}")
    def rule_record(practice_id: str, request: Request):
        with db.transaction() as s:
            return rule_practice.view(rule_practice.owned(s, user(s, request), practice_id))

    @app.post("/api/v1/rule-practices")
    async def rule_start(request: Request):
        return await mutate(request, "RulePracticeStart", "POST /rule-practices", rule_practice.start, 201)

    @app.post("/api/v1/rule-practices/{practice_id}/answers")
    async def rule_answer(practice_id: str, request: Request):
        return await mutate(request, "AnswerRequest", f"POST /rule-practices/{practice_id}/answers",
                            lambda s, u, b: rule_practice.answer(s, u, practice_id, b))

    @app.post("/api/v1/rule-practices/{practice_id}/decline")
    async def rule_decline(practice_id: str, request: Request):
        return await mutate(request, "EmptyRequest", f"POST /rule-practices/{practice_id}/decline",
                            lambda s, u, b: rule_practice.decline(s, u, practice_id))

    @app.get("/api/v1/patches/{patch_id}/rule-review")
    def rule_patch_review(patch_id: str, request: Request):
        with db.transaction() as s:
            return rule_practice.patch_rules(s, user(s, request), patch_id)

    @app.get("/api/v1/goal-conversations")
    def conversation_list(request: Request):
        with db.transaction() as s:
            return [r.data for r in s.scalars(select(GoalConversation).where(
                GoalConversation.owner_id == user(s, request), GoalConversation.status == "draft"
            ).order_by(GoalConversation.updated_at.desc()).limit(50)).all()]

    @app.get("/api/v1/goal-conversations/{conversation_id}")
    def conversation_get(conversation_id: str, request: Request):
        with db.transaction() as s:
            return owned_conversation(s, user(s, request), conversation_id).data

    async def conversation_turn(request, definition, conversation_id=None):
        value = await body(request, definition)
        operation = "POST /goal-conversations" + (f"/{conversation_id}/turns" if conversation_id else "")
        key = request.headers.get("idempotency-key")
        with db.transaction() as s:
            owner = user(s, request, True)
            # Replay completed requests before repeating inference; never send another owner's draft.
            replay = replay_idempotent(s, owner, operation, key, value)
            if replay is not None:
                return replay
            snapshot = conversations.prepare(s, owner, value, conversation_id)
        output = await run_in_threadpool(conversations.clarify, snapshot)
        with db.transaction() as s:
            current_owner = user(s, request, True)
            if current_owner != owner:
                raise ApiFailure("UNAUTHENTICATED", "请重新登录", 401)
            return idempotent(s, owner, operation, key, value,
                lambda: conversations.save(s, owner, value, snapshot, output, conversation_id))

    @app.post("/api/v1/goal-conversations")
    async def conversation_start(request: Request):
        return await conversation_turn(request, "GoalConversationStart")

    @app.post("/api/v1/goal-conversations/{conversation_id}/turns")
    async def conversation_continue(conversation_id: str, request: Request):
        return await conversation_turn(request, "GoalConversationTurnRequest", conversation_id)

    @app.post("/api/v1/goal-conversations/{conversation_id}/confirm")
    async def conversation_confirm(conversation_id: str, request: Request):
        return await mutate(request, "GoalConversationConfirm", f"POST /goal-conversations/{conversation_id}/confirm",
            lambda s, u, b: conversations.confirm(s, u, conversation_id, b))

    @app.patch("/api/v1/goal-conversations/{conversation_id}/draft")
    async def conversation_draft(conversation_id: str, request: Request):
        return await mutate(request, "GoalConversationDraftUpdate", f"PATCH /goal-conversations/{conversation_id}/draft",
            lambda s, u, b: conversations.save_draft(s, u, conversation_id, b))

    @app.get("/api/v1/goals")
    def goals(request: Request):
        with db.transaction() as s:
            return [
                goal_payload(g)
                for g in s.scalars(
                    select(Goal)
                    .where(Goal.owner_id == user(s, request), Goal.status != 'deleted')
                    .order_by(Goal.created_at.desc())
                ).all()
            ]

    @app.post("/api/v1/goals")
    async def create_goal(request: Request):
        return await mutate(
            request, "GoalInput", "POST /goals", service.create_goal, 201
        )

    @app.get("/api/v1/goals/{goal_id}")
    def get_goal(goal_id: str, request: Request):
        with db.transaction() as s:
            return goal_payload(owned_goal(s, user(s, request), goal_id))

    @app.patch("/api/v1/goals/{goal_id}")
    async def revise(goal_id: str, request: Request):
        return await mutate(
            request,
            "GoalRevision",
            "PATCH /goals/" + goal_id,
            lambda s, u, b: service.revise_goal(s, u, goal_id, b),
        )

    @app.post("/api/v1/goals/{goal_id}/graph-commands")
    async def graph_commands(goal_id: str, request: Request):
        from skillsmap.services.graph_commands import commit
        return await mutate(request,'GraphCommandRequest',f'POST /goals/{goal_id}/graph-commands',
            lambda s,u,b:commit(s,u,goal_id,b),201)

    @app.delete("/api/v1/goals/{goal_id}")
    async def delete_goal(goal_id: str, request: Request):
        from skillsmap.services.goal_lifecycle import delete
        return await mutate(request,'GoalDeleteRequest',f'DELETE /goals/{goal_id}',lambda s,u,b:delete(s,u,goal_id,b))

    @app.post("/api/v1/goals/{goal_id}/merge")
    async def merge_goal(goal_id: str, request: Request):
        from skillsmap.services.goal_merge import merge
        return await mutate(request, 'GoalMergeRequest', f'POST /goals/{goal_id}/merge',
            lambda s, u, b: merge(s, u, goal_id, b), 201)

    @app.get("/api/v1/goals/{goal_id}/memory-impact")
    async def goal_memory_impact(goal_id: str, request: Request):
        from skillsmap.services.goal_lifecycle import memory_impact
        with db.transaction() as s:
            return memory_impact(s,user(s,request),goal_id)

    @app.post("/api/v1/goals/{goal_id}/restore")
    async def restore_goal(goal_id: str, request: Request):
        from skillsmap.services.goal_lifecycle import restore
        return await mutate(request,'GoalDeleteRequest',f'POST /goals/{goal_id}/restore',lambda s,u,b:restore(s,u,goal_id,b))

    @app.post("/api/v1/goals/{goal_id}/generation-jobs")
    async def generation(goal_id: str, request: Request):
        return await mutate(
            request,
            "GenerationRequest",
            "POST /goals/" + goal_id + "/generation-jobs",
            lambda s, u, b: service.queue(s, u, goal_id, b, True),
            202,
        )

    @app.post("/api/v1/goals/{goal_id}/patch-proposals")
    async def proposal(goal_id: str, request: Request):
        return await mutate(
            request,
            "PatchRequest",
            "POST /goals/" + goal_id + "/patch-proposals",
            lambda s, u, b: service.queue(s, u, goal_id, b),
            202,
        )

    @app.get("/api/v1/goals/{goal_id}/patch-proposals")
    def proposals(goal_id: str, request: Request):
        with db.transaction() as s:
            owner = user(s, request)
            goal = owned_goal(s, owner, goal_id)
            return [
                patch_payload(s,p,goal,resolved_review_dependencies,settings)
                for p in s.scalars(
                    select(Patch).where(
                        Patch.owner_id == owner,
                        Patch.goal_id == goal_id,
                        Patch.status == "proposed",
                    )
                ).all()
            ]

    @app.get("/api/v1/goals/{goal_id}/learning-footprints")
    def learning_footprints(goal_id: str, request: Request, node_id: str | None = None, cursor: str | None = None):
        from skillsmap.services.learning_footprints import read
        with db.transaction() as s:
            return read(s, user(s, request), goal_id, node_id=node_id, cursor=cursor, settings=settings)

    @app.get('/api/v1/goals/{goal_id}/learning-studio')
    def learning_studio(goal_id: str, request: Request):
        from skillsmap.services.learning_studio import read
        with db.read() as s:
            return read(s,user(s,request),goal_id,settings)

    @app.get('/api/v1/goals/{goal_id}/blind-spots')
    def blind_spots(goal_id: str,request: Request):
        from skillsmap.services.learning_insights import blind_spots
        with db.read() as s:return blind_spots(s,user(s,request),goal_id,settings)

    @app.get('/api/v1/goals/{goal_id}/knowledge-bridges')
    def knowledge_bridges(goal_id: str,request: Request,source_goal_id: str | None=None,cursor: str | None=None):
        from skillsmap.services.learning_insights import bridges
        with db.read() as s:return bridges(s,user(s,request),goal_id,settings,source_goal_id,cursor)

    @app.post('/api/v1/goals/{goal_id}/route-sandbox')
    async def route_sandbox(goal_id: str, request: Request):
        from skillsmap.services.learning_studio import preview
        value=await body(request,'RouteSandboxRequest')
        with db.read() as s:
            return preview(s,user(s,request,True),goal_id,value,settings)

    @app.post('/api/v1/goals/{goal_id}/learning-sprint')
    async def learning_sprint(goal_id: str, request: Request):
        from skillsmap.services.learning_studio import save
        return await mutate(request,'LearningSprintRequest',f'POST /goals/{goal_id}/learning-sprint',
            lambda s,u,b:save(s,u,goal_id,b,settings))

    @app.get("/api/v1/jobs/{job_id}")
    def job(job_id: str, request: Request):
        with db.transaction() as s:
            row = s.scalar(
                select(Job).where(Job.id == job_id, Job.owner_id == user(s, request))
            )
            if not row:
                raise ApiFailure("NOT_FOUND", "找不到任务", 404)
            return job_payload(row)

    @app.post("/api/v1/jobs/{job_id}/cancel")
    async def cancel(job_id: str, request: Request):
        return await mutate(request, "JobCancelRequest", f"POST /jobs/{job_id}/cancel",
                            lambda s, u, b: cancel_job(s, u, job_id))

    @app.get("/api/v1/goals/{goal_id}/jobs")
    def jobs(goal_id: str, request: Request):
        with db.transaction() as s:
            owner = user(s, request)
            owned_goal(s, owner, goal_id)
            return [
                job_payload(j)
                for j in s.scalars(
                    select(Job)
                    .where(Job.owner_id == owner, Job.goal_id == goal_id)
                    .order_by(Job.created_at.desc())
                    .limit(20)
                ).all()
            ]

    @app.get("/api/v1/goals/{goal_id}/graph")
    def graph(goal_id: str, request: Request):
        with db.transaction() as s:
            result = current_graph(s, owned_goal(s, user(s, request), goal_id))
            if not result:
                raise ApiFailure("NOT_FOUND", "尚未接受初始地图", 404)
            return result

    @app.get("/api/v1/goals/{goal_id}/graph-versions")
    def versions(goal_id: str, request: Request):
        with db.transaction() as s:
            owned_goal(s, user(s, request), goal_id)
            return [
                {"graph_version": g.version, "created_at": g.created_at}
                for g in s.scalars(
                    select(GraphVersion)
                    .where(GraphVersion.goal_id == goal_id)
                    .order_by(GraphVersion.version)
                ).all()
            ]

    @app.get("/api/v1/patches/{patch_id}")
    def patch(patch_id: str, request: Request):
        with db.transaction() as s:
            row = s.scalar(
                select(Patch).where(
                    Patch.id == patch_id, Patch.owner_id == user(s, request)
                )
            )
            if not row:
                raise ApiFailure("NOT_FOUND", "找不到候选", 404)
            return patch_payload(s,row,owned_goal(s,user(s,request),row.goal_id),resolved_review_dependencies,settings)

    @app.get("/api/v1/patches/{patch_id}/review")
    def review_summary(patch_id: str, request: Request):
        with db.transaction() as s:
            owner = user(s, request)
            patch = s.scalar(select(Patch).where(Patch.id == patch_id, Patch.owner_id == owner))
            if patch is None:
                raise ApiFailure("NOT_FOUND", "找不到候选", 404)
            return public_summary(s,patch,owned_goal(s,owner,patch.goal_id),resolved_review_dependencies,settings)

    @app.post("/api/v1/patches/{patch_id}/human-review-package")
    async def human_review_package(patch_id: str,request: Request):
        from skillsmap.services.candidate_reviews import human_package
        return await mutate(request,"EmptyRequest",f"POST /patches/{patch_id}/human-review-package",
            lambda s,owner,value:human_package(s,owner,patch_id,manual_review_dependencies))

    @app.post("/api/v1/patches/{patch_id}/human-review-decisions")
    async def human_review_decisions(patch_id: str,request: Request):
        from skillsmap.services.candidate_reviews import submit_human_review
        return await mutate(request,"HumanReviewSubmission",f"POST /patches/{patch_id}/human-review-decisions",
            lambda s,owner,value:submit_human_review(s,owner,patch_id,value,manual_review_dependencies))

    @app.post("/api/v1/learner-events")
    async def event(request: Request):
        return await mutate(
            request,
            "SelfReportRequest",
            "POST /learner-events",
            service.self_report,
            201,
        )

    @app.get("/api/v1/learner-events")
    def events(request: Request, cursor: str | None = None, limit: int = 100):
        if not 1 <= limit <= 100:
            raise ApiFailure("VALIDATION_FAILED", "limit须为1到100")
        with db.transaction() as s:
            owner = user(s, request)
            q = select(LearnerEvent).where(LearnerEvent.owner_id == owner)
            if cursor:
                old = s.scalar(
                    select(LearnerEvent).where(
                        LearnerEvent.id == cursor, LearnerEvent.owner_id == owner
                    )
                )
                if not old:
                    raise ApiFailure("NOT_FOUND", "找不到游标", 404)
                from sqlalchemy import or_, and_

                q = q.where(
                    or_(
                        LearnerEvent.recorded_at > old.recorded_at,
                        and_(
                            LearnerEvent.recorded_at == old.recorded_at,
                            LearnerEvent.id > old.id,
                        ),
                    )
                )
            rows = s.scalars(
                q.order_by(LearnerEvent.recorded_at, LearnerEvent.id).limit(limit + 1)
            ).all()
            return {
                "items": [e.data for e in rows[:limit]],
                "next_cursor": rows[limit - 1].id if len(rows) > limit else None,
            }

    @app.get("/api/v1/goals/{goal_id}/view-state")
    def view(goal_id: str, request: Request):
        with db.transaction() as s:
            owned_goal(s, user(s, request), goal_id)
            row = s.get(View, goal_id)
            return row.data if row else default_view()

    @app.put("/api/v1/goals/{goal_id}/view-state")
    async def update_view(goal_id: str, request: Request):
        return await mutate(
            request,
            "ViewUpdate",
            "PUT /goals/" + goal_id + "/view-state",
            lambda s, u, b: service.update_view(s, u, goal_id, b),
        )

    @app.post("/api/v1/algorithm-agent-conversations")
    async def agent_start(request: Request):
        return await mutate(request, "AlgorithmAgentConversationStart", "POST /algorithm-agent-conversations",
            lambda s,u,b: agents.start(s,u,b))

    @app.get("/api/v1/algorithm-agent-conversations")
    def agent_list(request: Request, goal_id: str | None = None):
        from skillsmap.models.entities import BoundedAgentConversation as AgentConversation
        with db.transaction() as s:
            owner=user(s,request)
            query=select(AgentConversation).where(AgentConversation.owner_id==owner)
            if goal_id:
                owned_goal(s,owner,goal_id)
                query=query.where(AgentConversation.goal_id==goal_id)
            return [r.data for r in s.scalars(query.order_by(AgentConversation.updated_at.desc()).limit(50)).all()]

    @app.get("/api/v1/algorithm-agent-conversations/{conversation_id}")
    def agent_get(conversation_id: str, request: Request):
        with db.transaction() as s:
            return agents.view(s,user(s,request),conversation_id)

    @app.post("/api/v1/algorithm-agent-conversations/{conversation_id}/turns")
    async def agent_turn(conversation_id: str, request: Request):
        value=await body(request,"AgentTurnRequest")
        operation=f"POST /algorithm-agent-conversations/{conversation_id}/turns"
        key=request.headers.get("idempotency-key")
        with db.transaction() as s:
            owner=user(s,request,True)
            replay=replay_idempotent(s,owner,operation,key,value)
            if replay is not None: return replay
            snapshot=agents.prepare(s,owner,conversation_id,value)
        decision=await run_in_threadpool(agents.decide,snapshot)
        with db.transaction() as s:
            if user(s,request,True)!=owner:
                raise ApiFailure("UNAUTHENTICATED","请重新登录",401)
            return idempotent(s,owner,operation,key,value,
                lambda: agents.save_turn(s,owner,conversation_id,value,snapshot,decision))

    @app.post("/api/v1/algorithm-agent-conversations/{conversation_id}/actions")
    async def agent_action(conversation_id: str, request: Request):
        value=await body(request,"AgentActionDecision")
        operation=f"POST /algorithm-agent-conversations/{conversation_id}/actions"
        key=request.headers.get("idempotency-key")
        from skillsmap.services.bounded_agent_conversations import owned as owned_agent, version as agent_version, update as agent_update
        with db.transaction() as s:
            owner=user(s,request,True)
            replay=replay_idempotent(s,owner,operation,key,value)
            if replay is not None: return replay
            row=owned_agent(s,owner,conversation_id)
            agent_version(row,value['base_conversation_version'])
            action=row.data.get('active_action')
            if not action or action['action_id']!=value['action_id']:
                raise ApiFailure("VERSION_CONFLICT","行动不存在或已处理",409)
            if not value['accept'] or action['kind']!='clarify_goal':
                return idempotent(s,owner,operation,key,value,lambda:agents.execute(s,owner,conversation_id,value))
            target=row.data.get('goal_conversation_id')
            draft_value={'message':action['parameters']['instruction'],'draft_spec':{}}
            if target:
                draft_value['base_conversation_version']=owned_conversation(s,owner,target).version
            snapshot=conversations.prepare(s,owner,draft_value,target)
        output=await run_in_threadpool(conversations.clarify,snapshot)
        with db.transaction() as s:
            if user(s,request,True)!=owner:
                raise ApiFailure("UNAUTHENTICATED","请重新登录",401)
            def save():
                row=owned_agent(s,owner,conversation_id,True)
                agent_version(row,value['base_conversation_version'])
                draft=conversations.save(s,owner,draft_value,snapshot,output,target)
                agent_update(row,{**row.data,'active_action':None,'goal_conversation_id':draft['conversation_id']})
                return agents.view(s,owner,conversation_id)
            return idempotent(s,owner,operation,key,value,save)

    @app.post("/api/v1/algorithm-agent-conversations/{conversation_id}/goal")
    async def agent_goal(conversation_id: str, request: Request):
        return await mutate(request,"AgentAttachGoal",f"POST /algorithm-agent-conversations/{conversation_id}/goal",
            lambda s,u,b:agents.attach(s,u,conversation_id,b))

    @app.get("/api/v1/goals/{goal_id}/learning-advice")
    def learning_advice(goal_id: str, request: Request):
        from skillsmap.services.learning_advice import advice
        with db.transaction() as s:
            return advice(s,user(s,request),goal_id,settings)

    @app.get("/api/v1/goals/{goal_id}/learning-history")
    def learning_history(goal_id: str, request: Request, include_records: bool = True):
        from skillsmap.services.learning_history import history
        with db.transaction() as s:
            return history(s,user(s,request),goal_id,include_records)

    @app.get("/api/v1/patches/{patch_id}/human-review-package")
    def human_package(patch_id: str, request: Request):
        from skillsmap.services.human_reviews import review_package
        with db.transaction() as s:
            return review_package(s,user(s,request),patch_id,settings)

    @app.post("/api/v1/patches/{patch_id}/human-review")
    async def human_submit(patch_id: str, request: Request):
        from skillsmap.services.human_reviews import submit
        return await mutate(request,"HumanReviewSubmit",f"POST /patches/{patch_id}/human-review",
            lambda s,u,b:submit(s,u,patch_id,b,settings))

    @app.post("/api/v1/patches/{patch_id}/review-materials")
    async def human_materials(patch_id: str, request: Request):
        from skillsmap.services.human_reviews import supply_materials
        return await mutate(request,"HumanReviewMaterials",f"POST /patches/{patch_id}/review-materials",
            lambda s,u,b:supply_materials(s,u,patch_id,b,settings))

    @app.post("/api/v1/patches/{patch_id}/{decision}")
    async def decide(patch_id: str, decision: str, request: Request):
        if decision not in ("accept", "reject"):
            raise ApiFailure("NOT_FOUND", "找不到操作", 404)
        return await mutate(
            request,
            "PatchDecision",
            f"POST /patches/{patch_id}/{decision}",
            lambda s, u, b: service.decision(s, u, patch_id, b, decision == "accept"),
        )

    return app
