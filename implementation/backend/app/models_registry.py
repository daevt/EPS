"""Imports every model module so ``Base.metadata`` is complete (Alembic, tests).

Add each new module's models here when it is created.
"""

from app.core import idempotency_models  # noqa: F401
from app.models_base import Base
from app.modules.audit import models as audit_models  # noqa: F401
from app.modules.auth import models as auth_models  # noqa: F401
from app.modules.delivery import models as delivery_models  # noqa: F401
from app.modules.disputes import models as dispute_models  # noqa: F401
from app.modules.escrow import models as escrow_models  # noqa: F401
from app.modules.evidence import models as evidence_models  # noqa: F401
from app.modules.merchant import models as merchant_models  # noqa: F401
from app.modules.notifications import models as notification_models  # noqa: F401
from app.modules.payments import models as payment_models  # noqa: F401
from app.modules.policy import models as policy_models  # noqa: F401
from app.modules.refunds import models as refund_models  # noqa: F401
from app.modules.users import models as user_models  # noqa: F401

metadata = Base.metadata
