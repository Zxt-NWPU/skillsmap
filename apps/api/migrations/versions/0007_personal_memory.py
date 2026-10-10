"""Tagged personal memory; preserve old learning and dialogue records."""
import json
from uuid import uuid5, NAMESPACE_URL
from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = depends_on = None


def upgrade():
    table=op.create_table('user_memories',sa.Column('id',sa.String(160),primary_key=True),sa.Column('owner_id',sa.String(160),sa.ForeignKey('users.id'),nullable=False),sa.Column('status',sa.String(32),nullable=False),sa.Column('version',sa.Integer(),nullable=False),sa.Column('data',sa.JSON(),nullable=False),sa.Column('updated_at',sa.String(64),nullable=False))
    for name in ('owner_id','status','updated_at'):op.create_index('ix_user_memories_'+name,'user_memories',[name])
    connection=op.get_bind()
    inserted=set()
    def insert(owner,quote,tags,kind,at,key,conversation=None,goal=None):
        if not isinstance(quote,str) or not quote.strip():return
        id=str(uuid5(NAMESPACE_URL,'skillsmap:memory:'+owner+':'+key))
        if id in inserted:return
        inserted.add(id)
        labels=list(dict.fromkeys(str(t)[:80] for t in tags if t))[:12]
        data=dict(memory_id=id,memory_version=1,status='active',content=quote[:1200],tags=labels,kind=kind,quotes=[quote[:1000]],evidence_status='unverified',conversation_id=conversation,goal_id=goal,created_at=at,updated_at=at,origin='legacy')
        connection.execute(table.insert().values(id=id,owner_id=owner,status='active',version=1,data=data,updated_at=at))
    for row in connection.execute(sa.text('SELECT id,owner_id,goal_id,data,updated_at FROM agent_conversations')).mappings():
        data=json.loads(row['data']) if isinstance(row['data'],str) else row['data']
        for message in data.get('messages',[]):
            for action in message.get('actions',[]):
                for item in action.get('data',{}).get('ability_observations',[]):
                    insert(row['owner_id'],item['quote'],item['coverage'],'ability',item['created_at'],item['observation_id'],row['id'],row['goal_id'])
    for row in connection.execute(sa.text('SELECT id,owner_id,goal_id,data,recorded_at FROM learner_events')).mappings():
        data=json.loads(row['data']) if isinstance(row['data'],str) else row['data']
        if data.get('kind')=='self_report':insert(row['owner_id'],data.get('note',''),['学习记录'],'progress',row['recorded_at'],row['id'],goal=row['goal_id'])


def downgrade():
    raise RuntimeError('Memory deletion requires an explicit data retention decision')
