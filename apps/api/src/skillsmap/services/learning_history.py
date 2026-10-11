"""Full authorized history export, with distinct practice and assessment types."""
from sqlalchemy import select
from skillsmap.core.errors import ApiFailure, timestamp
from skillsmap.core.contracts import validate
from skillsmap.models.entities import LearnerEvent, FormalCheck, RulePractice
from skillsmap.repositories.database import owned_goal
from skillsmap.services import formal_checks, rule_practice


def history(s, owner, goal_id, include_records=True):
    goal=owned_goal(s,owner,goal_id)
    value=dict(goal_id=goal.id,goal_version=goal.goal_version,graph_version=goal.graph_version,
        exported_at=timestamp(),records_included=include_records,learner_events=[],formal_checks=[],rule_practices=[])
    if include_records:
        for model, key, render in ((LearnerEvent,'learner_events',lambda row:row.data),
            (FormalCheck,'formal_checks',lambda row:formal_checks.view(row,owner)),(RulePractice,'rule_practices',rule_practice.view)):
            rows=s.scalars(select(model).where(model.owner_id==owner,model.goal_id==goal.id)
                .order_by(model.id).limit(10001)).all()
            if len(rows)>10000:raise ApiFailure('VALIDATION_FAILED','记录超过完整导出上限，不能静默截断')
            value[key]=[render(row) for row in rows]
    validate(value,'LearningHistory')
    return value
