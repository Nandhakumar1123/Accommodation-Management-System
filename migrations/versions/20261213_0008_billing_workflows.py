"""Complete billing workflow fields and payment allocations."""

from collections.abc import Sequence
from decimal import Decimal
from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261213_0008"
down_revision: Union[str, None] = "20261212_0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "rent_configurations",
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.add_column("rent_configurations", sa.Column("created_by", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_rent_configurations_created_by_users",
        "rent_configurations",
        "users",
        ["created_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.execute(
        sa.text(
            "UPDATE rent_configurations SET created_by = (SELECT MIN(id) FROM users) "
            "WHERE created_by IS NULL"
        )
    )
    op.alter_column("rent_configurations", "created_by", nullable=False)
    op.create_index("ix_rent_configurations_created_by", "rent_configurations", ["created_by"])

    op.add_column("resident_charges", sa.Column("due_date", sa.Date(), nullable=True))
    op.add_column(
        "resident_charges",
        sa.Column("status", sa.String(length=20), server_default="Pending", nullable=False),
    )
    op.add_column(
        "resident_charges",
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_check_constraint(
        "ck_resident_charges_status",
        "resident_charges",
        "status IN ('Pending', 'Partially Paid', 'Paid', 'Overdue')",
    )
    op.drop_index("uq_resident_charges_monthly_rent", table_name="resident_charges")
    op.create_index(
        "uq_resident_charges_monthly_rent",
        "resident_charges",
        ["allocation_id", "billing_year", "billing_month"],
        unique=True,
        postgresql_where=sa.text("charge_type = 'Rent' AND entry_type = 'Charge'"),
        sqlite_where=sa.text("charge_type = 'Rent' AND entry_type = 'Charge'"),
    )

    op.add_column("payments", sa.Column("notes", sa.Text(), nullable=True))
    op.create_table(
        "payment_allocations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("charge_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_payment_allocations_amount_positive"),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["charge_id"], ["resident_charges.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("payment_id", "charge_id", name="uq_payment_allocations_payment_charge"),
    )
    op.create_index("ix_payment_allocations_payment_id", "payment_allocations", ["payment_id"])
    op.create_index("ix_payment_allocations_charge_id", "payment_allocations", ["charge_id"])

    bind = op.get_bind()
    payments = bind.execute(
        sa.text(
            "SELECT id, resident_id, amount FROM payments "
            "WHERE status = 'Completed' ORDER BY resident_id, payment_date, id"
        )
    ).mappings()
    charges_by_resident: dict[int, list[dict]] = {}
    for payment in payments:
        resident_id = payment["resident_id"]
        if resident_id not in charges_by_resident:
            charges = bind.execute(
                sa.text(
                    "SELECT id, amount FROM resident_charges "
                    "WHERE resident_id = :resident_id AND entry_type = 'Charge' "
                    "ORDER BY billing_year, billing_month, id"
                ),
                {"resident_id": resident_id},
            ).mappings()
            charges_by_resident[resident_id] = [
                {"id": row["id"], "amount": Decimal(row["amount"]), "allocated": Decimal("0.00")}
                for row in charges
            ]
        remaining = Decimal(payment["amount"])
        for charge in charges_by_resident[resident_id]:
            outstanding = charge["amount"] - charge["allocated"]
            allocated = min(remaining, outstanding)
            if allocated > 0:
                bind.execute(
                    sa.text(
                        "INSERT INTO payment_allocations (payment_id, charge_id, amount) "
                        "VALUES (:payment_id, :charge_id, :amount)"
                    ),
                    {"payment_id": payment["id"], "charge_id": charge["id"], "amount": allocated},
                )
                charge["allocated"] += allocated
                remaining -= allocated
            if remaining <= 0:
                break

    op.execute(
        sa.text(
            "UPDATE resident_charges SET status = CASE "
            "WHEN COALESCE((SELECT SUM(pa.amount) FROM payment_allocations pa "
            "JOIN payments p ON p.id = pa.payment_id "
            "WHERE pa.charge_id = resident_charges.id AND p.status = 'Completed'), 0) >= amount "
            "THEN 'Paid' "
            "WHEN COALESCE((SELECT SUM(pa.amount) FROM payment_allocations pa "
            "JOIN payments p ON p.id = pa.payment_id "
            "WHERE pa.charge_id = resident_charges.id AND p.status = 'Completed'), 0) > 0 "
            "THEN 'Partially Paid' ELSE 'Pending' END"
        )
    )


def downgrade() -> None:
    op.drop_index("ix_payment_allocations_charge_id", table_name="payment_allocations")
    op.drop_table("payment_allocations")
    op.drop_column("payments", "notes")
    op.drop_index("uq_resident_charges_monthly_rent", table_name="resident_charges")
    op.create_index(
        "uq_resident_charges_monthly_rent",
        "resident_charges",
        ["resident_id", "billing_year", "billing_month"],
        unique=True,
        postgresql_where=sa.text("charge_type = 'Rent' AND entry_type = 'Charge'"),
        sqlite_where=sa.text("charge_type = 'Rent' AND entry_type = 'Charge'"),
    )
    op.drop_constraint("ck_resident_charges_status", "resident_charges", type_="check")
    op.drop_column("resident_charges", "updated_at")
    op.drop_column("resident_charges", "status")
    op.drop_column("resident_charges", "due_date")
    op.drop_index("ix_rent_configurations_created_by", table_name="rent_configurations")
    op.drop_constraint("fk_rent_configurations_created_by_users", "rent_configurations", type_="foreignkey")
    op.drop_column("rent_configurations", "created_by")
    op.drop_column("rent_configurations", "is_active")
