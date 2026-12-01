"""Assign stable eight-digit public member numbers without changing account IDs."""
from alembic import op
import sqlalchemy as sa

revision = 'b0c1d2e3f4a5'
down_revision = 'a9b0c1d2e3f4'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if 'member_number_sequence' not in sa.inspect(bind).get_table_names():
        op.create_table('member_number_sequence', sa.Column('id', sa.Integer(), primary_key=True, autoincrement=False),
                        sa.Column('last_number', sa.Integer(), nullable=False))
    if 'member_no' not in {col['name'] for col in sa.inspect(bind).get_columns('members')}:
        op.add_column('members', sa.Column('member_no', sa.Integer(), nullable=True))
    rows = bind.execute(sa.text('SELECT id, member_no FROM members ORDER BY created_at, id')).all()
    sequence = bind.execute(sa.text('SELECT last_number FROM member_number_sequence WHERE id=1')).scalar()
    last = max([10000000, sequence or 10000000] + [row.member_no for row in rows if row.member_no is not None])
    for row in rows:
        if row.member_no is None:
            last += 1
            if last > 99999999:
                raise RuntimeError('Member number range exhausted')
            bind.execute(sa.text('UPDATE members SET member_no=:number WHERE id=:id'), {'number': last, 'id': row.id})
    if sequence is None:
        bind.execute(sa.text('INSERT INTO member_number_sequence (id,last_number) VALUES (1,:last)'), {'last': last})
    elif sequence < last:
        bind.execute(sa.text('UPDATE member_number_sequence SET last_number=:last WHERE id=1'), {'last': last})
    inspector = sa.inspect(bind)
    has_unique = any(item['column_names'] == ['member_no'] for item in inspector.get_unique_constraints('members'))
    has_check = any(item['name'] == 'ck_member_no_range' for item in inspector.get_check_constraints('members'))
    with op.batch_alter_table('members') as batch:
        batch.alter_column('member_no', existing_type=sa.Integer(), nullable=False)
        if not has_unique:
            batch.create_unique_constraint('uq_member_member_no', ['member_no'])
        if not has_check:
            batch.create_check_constraint('ck_member_no_range', 'member_no BETWEEN 10000001 AND 99999999')


def downgrade():
    with op.batch_alter_table('members') as batch:
        batch.drop_constraint('ck_member_no_range', type_='check')
        batch.drop_column('member_no')
    op.drop_table('member_number_sequence')
