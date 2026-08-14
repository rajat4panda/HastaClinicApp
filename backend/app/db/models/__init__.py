"""
Aggregated model imports — Step 14: accounting models added.
P2-01/02/03: PaymentIntent + RazorpayWebhookEvent added.
"""
from .base import Base, TimestampMixin, UUIDMixin                  # noqa: F401
from .branch import Branch                                          # noqa: F401
from .user import User, UserRole, StaffRefreshToken                 # noqa: F401
from .patient import Patient, Gender                                # noqa: F401
from .appointment import Appointment, AppointmentStatus, BookingChannel  # noqa: F401
from .staff import Room, Equipment, StaffSchedule, StaffLeave      # noqa: F401
from .clinical import (                                             # noqa: F401
    ClinicalNote,
    TreatmentPlan, TreatmentPlanItem, TreatmentPlanStatus,
    DentalSitting, DentalSittingItem,
)
from .dental import (                                               # noqa: F401
    DentalCourse, DentalCourseMilestone,
    DentalCourseStatus, DentalMilestoneStatus,
)
from .package import (                                              # noqa: F401
    Package, PackageItem, PatientPackage, PatientPackageSession,
    PackageCategory, PackageStatus,
)
from .wallet import (                                               # noqa: F401
    MembershipTier, PatientMembership,
    GiftCard, GiftCardTransaction,
    PromoCode,
)
from .invoice import (                                              # noqa: F401
    Invoice, InvoiceItem, InvoiceStatus, InvoiceItemType, ZohoSyncStatus,
)
from .payment import (                                              # noqa: F401
    Payment, PaymentSplit, PaymentMode, PaymentStatus,
    ReconciliationStatus, DayEndReconciliation, DayClosureStatus,
)
from .payment_intent import (                                       # noqa: F401  ← P2-01
    PaymentIntent, PaymentIntentStatus, PaymentIntentPurpose,
    PaymentGatewayProvider, VALID_TRANSITIONS,
)
from .razorpay_webhook_event import RazorpayWebhookEvent            # noqa: F401  ← P2-03
from .inventory import (                                            # noqa: F401
    InventoryCategory, InventoryItem,
    GoodsReceivedNote, GRNItem,
    PurchaseOrder, PurchaseOrderItem,
    StockDispersal, StockDispersalItem,
    StockMovement, MovementType,
)
from .automation import AutomationRule, RuleExecution              # noqa: F401
from .accounting import (                                           # noqa: F401  ← Step 14
    AccountingPeriod, JournalEntry, JournalEntryLine,
    CHART_OF_ACCOUNTS, PAYMENT_MODE_TO_ACCOUNT,
)
from .zoho import ZohoSyncLog, ZohoEntityType, ZohoStatus          # noqa: F401
from .audit import AuditLog                                         # noqa: F401
from .customer import Customer, CustomerRefreshToken                # noqa: F401  ← Step C1
from .customer_patient import CustomerPatient                       # noqa: F401  ← P1-07
from .service import Service, ServiceCategory                         # noqa: F401  ← Step C2
from .service_consumable import ServiceConsumable                       # noqa: F401  ← S19 (P5-04b)
from .callback_request import CallbackRequest, CallbackStatus         # noqa: F401  ← P2-08
from .waitlist import WaitlistEntry, WaitlistStatus                   # noqa: F401  ← P3-07
from .clinical_photo import (                                         # noqa: F401  ← P3-02
    ClinicalPhoto, PhotoType, WatermarkStatus, StorageBackendName,
)
from .gdpr_deletion_request import (                                  # noqa: F401  ← S2.4
    GDPRDeletionRequest, DeletionStatus,
)
from .lead import (                                                   # noqa: F401  ← S4
    Lead, LeadStage, LeadLostReason,
    LeadActivity, LeadActivityType,
    LeadScoreBucket,                                                  # ← S12-01
)
from .ad_platform import (                                            # noqa: F401  ← S6
    AdAccount, AdAccountStatus, AdProvider,
    AdCampaign, AdSpendDaily,
)
from .quote import (                                                  # noqa: F401  ← S7
    Quote, QuoteLineItem, QuoteEvent,
    QuoteStatus, QuoteEventType,
)
from .membership import (                                             # noqa: F401  ← S9-06
    MembershipPlan, PlanEntitlement,
    MembershipSubscription, MembershipEntitlement, MembershipRedemption,
    MembershipBillingCycle, MembershipStatus, RedemptionSource,
)
from .referral import (                                               # noqa: F401  ← S9-11
    PatientWallet, WalletLedger, ReferralEvent,
    WalletLedgerKind, ReferralStatus,
)
from .emi_repayment import (                                          # noqa: F401  ← S10-08
    EmiRepaymentEvent, EmiRepaymentSource,
)
from .progress import (                                               # noqa: F401  ← S11-01
    ProgressMeasurement, MeasurementGoal, ProgressAlert,
    MeasurementSource, MeasurementGoalStatus,
    ProgressAlertType, ProgressAlertStatus,
)
from .incentive import (                                              # noqa: F401  ← S14-01
    CommissionRule, CommissionRuleKind,
    CommissionEvent, CommissionEventType, CommissionEventStatus,
    PayoutPeriod, PayoutPeriodStatus,
    StaffPayoutStatement,
)
from .recommendation import (                                         # noqa: F401  ← S15-01
    Recommendation, RecommendationType, RecommendationStatus,
    RecommendationConfidence, RecommendationSource,
    RecommendationInteraction, RecommendationInteractionKind,
    CfItemSimilarity,
)
from .marketing import (                                              # noqa: F401  ← S16-01
    MarketingSegment, MarketingStaticList, MarketingStaticListMember,
    MarketingCampaign, CampaignEnrollment, CampaignSend,
    CampaignEngagement, CampaignConversion,
    CampaignStatus, AudienceKind, TriggerKind,
    EnrollmentStatus, EnrollmentSource,
    SendChannel, SendStatus, EngagementKind, ConversionKind,
    MarketingPreferenceAudit, PreferenceChangeSource,                 # ← S16.5-lite
)
from .allocation import (                                             # noqa: F401  ← S17-A
    AllocationStrategy, LeadAllocationRule,
)
from .hgpp import (                                                 # noqa: F401  ← S31
    HgppRateCard, HgppParticipant, HgppMonthlyRecord, HgppMonthStatus,
)
from .whatsapp_message import (                                       # noqa: F401  ← S29
    WhatsAppMessage, WhatsAppDirection,
)

__all__ = [
    "Base", "TimestampMixin", "UUIDMixin",
    "Branch", "User", "UserRole", "Patient", "Gender",
    "StaffRefreshToken",
    "Appointment", "AppointmentStatus", "BookingChannel",
    "Room", "Equipment", "StaffSchedule", "StaffLeave",
    "ClinicalNote",
    "TreatmentPlan", "TreatmentPlanItem", "TreatmentPlanStatus",
    "DentalSitting", "DentalSittingItem",
    "DentalCourse", "DentalCourseMilestone", "DentalCourseStatus", "DentalMilestoneStatus",
    "Package", "PackageItem", "PatientPackage", "PatientPackageSession",
    "PackageCategory", "PackageStatus",
    "MembershipTier", "PatientMembership",
    "GiftCard", "GiftCardTransaction", "PromoCode",
    "Invoice", "InvoiceItem", "InvoiceStatus", "InvoiceItemType", "ZohoSyncStatus",
    "Payment", "PaymentSplit", "PaymentMode", "PaymentStatus",
    "ReconciliationStatus", "DayEndReconciliation", "DayClosureStatus",
    "PaymentIntent", "PaymentIntentStatus", "PaymentIntentPurpose",
    "PaymentGatewayProvider", "VALID_TRANSITIONS",
    "RazorpayWebhookEvent",
    "InventoryCategory", "InventoryItem",
    "GoodsReceivedNote", "GRNItem",
    "PurchaseOrder", "PurchaseOrderItem",
    "StockDispersal", "StockDispersalItem",
    "StockMovement", "MovementType",
    "AutomationRule", "RuleExecution",
    "AccountingPeriod", "JournalEntry", "JournalEntryLine",
    "CHART_OF_ACCOUNTS", "PAYMENT_MODE_TO_ACCOUNT",
    "ZohoSyncLog", "ZohoEntityType", "ZohoStatus",
    "AuditLog",
    "Customer", "CustomerRefreshToken",
    "CustomerPatient",
    "Service", "ServiceCategory",
    "CallbackRequest", "CallbackStatus",
    "WaitlistEntry", "WaitlistStatus",
    "ClinicalPhoto", "PhotoType", "WatermarkStatus", "StorageBackendName",
    "GDPRDeletionRequest", "DeletionStatus",
    "Lead", "LeadStage", "LeadLostReason",
    "LeadActivity", "LeadActivityType",
    "LeadScoreBucket",                                  # S12-01
    "AdAccount", "AdAccountStatus", "AdProvider",
    "AdCampaign", "AdSpendDaily",
    "Quote", "QuoteLineItem", "QuoteEvent",
    "QuoteStatus", "QuoteEventType",
    # S9-06 — Memberships
    "MembershipPlan", "PlanEntitlement",
    "MembershipSubscription", "MembershipEntitlement", "MembershipRedemption",
    "MembershipBillingCycle", "MembershipStatus", "RedemptionSource",
    # S9-11 — Referrals + wallet
    "PatientWallet", "WalletLedger", "ReferralEvent",
    "WalletLedgerKind", "ReferralStatus",
    # S10-08 — EMI repayments
    "EmiRepaymentEvent", "EmiRepaymentSource",
    # S11-01 — Clinical progress tracking
    "ProgressMeasurement", "MeasurementGoal", "ProgressAlert",
    "MeasurementSource", "MeasurementGoalStatus",
    "ProgressAlertType", "ProgressAlertStatus",
    # S14-01 — Staff incentive engine
    "CommissionRule", "CommissionRuleKind",
    "CommissionEvent", "CommissionEventType", "CommissionEventStatus",
    "PayoutPeriod", "PayoutPeriodStatus",
    "StaffPayoutStatement",
    # S15-01 — Recommendation engine
    "Recommendation", "RecommendationType", "RecommendationStatus",
    "RecommendationConfidence", "RecommendationSource",
    "RecommendationInteraction", "RecommendationInteractionKind",
    "CfItemSimilarity",
    # S16-01 — Marketing automation engine
    "MarketingSegment", "MarketingStaticList", "MarketingStaticListMember",
    "MarketingCampaign", "CampaignEnrollment", "CampaignSend",
    "CampaignEngagement", "CampaignConversion",
    "CampaignStatus", "AudienceKind", "TriggerKind",
    "EnrollmentStatus", "EnrollmentSource",
    "SendChannel", "SendStatus", "EngagementKind", "ConversionKind",
    # S16.5-lite — Marketing preference self-service + audit
    "MarketingPreferenceAudit", "PreferenceChangeSource",
    # S17-A — Lead allocation
    "AllocationStrategy", "LeadAllocationRule",
    # S29 — WhatsApp inbound inbox
    "WhatsAppMessage", "WhatsAppDirection",
    # S31 — HGPP doctor pay
    "HgppRateCard", "HgppParticipant", "HgppMonthlyRecord", "HgppMonthStatus",
]
