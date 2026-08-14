"""
Report service registry. To add a report: create a class inheriting BaseReport
and register it here.
"""
from app.reports.services.ar_ageing       import ARAgingReport
from app.reports.services.tender_recon    import TenderReconReport
from app.reports.services.gp_service      import GPServiceReport
from app.reports.services.inv_valuation   import InventoryValuationReport
from app.reports.services.expiring_stock  import ExpiringStockReport
from app.reports.services.dsr_wrapper     import DSRReport
from app.reports.services.gst_wrapper     import GSTSummaryReport
from app.reports.services.emi_ageing      import EMIAgingReport       # S9-04
from app.reports.services.crm_reports     import (                    # S17-B
    AgentPerformanceReport,
    CampaignPerformanceReport,
    FollowupActivityReport,
    LeadFunnelReport,
    LeadSourceReport,
    LostReasonsReport,
)


REPORT_REGISTRY = {
    "dsr":             DSRReport(),
    "gst_summary":     GSTSummaryReport(),
    "ar_ageing":       ARAgingReport(),
    "tender_recon":    TenderReconReport(),
    "gp_service":      GPServiceReport(),
    "inv_valuation":   InventoryValuationReport(),
    "expiring_stock":  ExpiringStockReport(),
    "emi_ageing":      EMIAgingReport(),                                # S9-04
    # S17-B — CRM
    "lead_funnel":          LeadFunnelReport(),
    "lead_source":          LeadSourceReport(),
    "agent_performance":    AgentPerformanceReport(),
    "lost_reasons":         LostReasonsReport(),
    "followup_activity":    FollowupActivityReport(),
    "campaign_performance": CampaignPerformanceReport(),
}

__all__ = ["REPORT_REGISTRY"]
