
"""add next of kin fields to loans and drop unused weekly_period_anchor

Revision ID: aa6ae42c4577
Revises: 679f33970481
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = 'aa6ae42c4577'
down_revision = '679f33970481'
branch_labels = None
depends_on = None


def upgrade():
    inspector = inspect(op.get_bind())
    existing_columns = {
        column['name']
        for column in inspector.get_columns('loans')
    }

    # Add the Next of Kin fields only if they do not already exist.
    with op.batch_alter_table('loans') as batch_op:
        if 'next_of_kin_name' not in existing_columns:
            batch_op.add_column(sa.Column(
                'next_of_kin_name', sa.String(length=120), nullable=True
            ))
        if 'next_of_kin_id' not in existing_columns:
            batch_op.add_column(sa.Column(
                'next_of_kin_id', sa.String(length=20), nullable=True
            ))
        if 'next_of_kin_relationship' not in existing_columns:
            batch_op.add_column(sa.Column(
                'next_of_kin_relationship', sa.String(length=50), nullable=True
            ))
        if 'next_of_kin_phone' not in existing_columns:
            batch_op.add_column(sa.Column(
                'next_of_kin_phone', sa.String(length=20), nullable=True
            ))

        if 'weekly_period_anchor' in existing_columns:
            batch_op.drop_column('weekly_period_anchor')


def downgrade():
    # Restore weekly_period_anchor if it is missing.
    inspector = inspect(op.get_bind())
    existing_columns = {
        column['name']
        for column in inspector.get_columns('loans')
    }

    with op.batch_alter_table('loans') as batch_op:
        if 'weekly_period_anchor' not in existing_columns:
            batch_op.add_column(sa.Column(
                'weekly_period_anchor', sa.Date(), nullable=True
            ))
