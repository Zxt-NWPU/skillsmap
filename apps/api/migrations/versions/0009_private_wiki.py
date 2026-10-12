"""Account-owned working Wiki and append-only lifecycle revisions."""
from alembic import op
import sqlalchemy as sa

revision = '0009'
down_revision = '0008'
branch_labels = depends_on = None


def upgrade():
    op.create_table('wiki_documents',
        sa.Column('id',sa.String(160),primary_key=True),
        sa.Column('owner_id',sa.String(160),sa.ForeignKey('users.id'),nullable=False),
        sa.Column('goal_id',sa.String(160),sa.ForeignKey('goals.id'),nullable=False,unique=True),
        sa.Column('version',sa.Integer(),nullable=False),
        sa.Column('data',sa.JSON(),nullable=False),sa.Column('updated_at',sa.String(64),nullable=False))
    op.create_index('ix_wiki_documents_owner_id','wiki_documents',['owner_id'])
    op.create_table('wiki_revisions',
        sa.Column('id',sa.String(160),primary_key=True),
        sa.Column('document_id',sa.String(160),sa.ForeignKey('wiki_documents.id'),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),sa.Column('data',sa.JSON(),nullable=False),
        sa.Column('created_at',sa.String(64),nullable=False))
    op.create_index('ix_wiki_revisions_document_id','wiki_revisions',['document_id'])


def downgrade():
    raise RuntimeError('Private Wiki history must be restored from backup, not dropped')
