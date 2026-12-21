"""
Simulation API Routes.

Provides endpoints to run and view OPD day simulations.
"""

from fastapi import APIRouter
from src.models import SimulationResult
from src.services.simulation import run_simulation, get_last_simulation


router = APIRouter(prefix="/simulation", tags=["Simulation"])


@router.post(
    "/run",
    response_model=SimulationResult,
    summary="Run full OPD day simulation",
    description="""
    Run a complete OPD day simulation with:
    - 3 doctors across different departments
    - Multiple time slots per doctor
    - Mixed token sources (online, walk-in, paid, follow-up)
    - Cancellations, no-shows, delays, and emergencies
    
    Returns detailed results including:
    - Event log
    - Token reassignments
    - Doctor summaries
    - Aggregate statistics
    """
)
async def run_opd_simulation():
    """
    Execute a full OPD day simulation.
    
    This resets the data store and simulates a realistic OPD day
    with various scenarios and edge cases.
    """
    result = run_simulation()
    return result


@router.get(
    "/events",
    summary="Get simulation event log",
    description="Returns the event log from the last simulation run."
)
async def get_simulation_events():
    """Get the list of events from the last simulation (empty if none has run)."""
    result = get_last_simulation()
    events = result.events if result else []
    return {"events": events, "count": len(events)}


@router.post(
    "/run-summary",
    summary="Run simulation and return summary only",
    description="Run simulation and return a condensed summary suitable for display."
)
async def run_simulation_summary():
    """
    Run simulation and return a formatted summary.
    
    Returns a human-readable summary of the simulation results.
    """
    result = run_simulation()
    
    # Format summary for display
    summary_lines = [
        "=" * 60,
        "OPD DAY SIMULATION SUMMARY",
        "=" * 60,
        "",
        f"📊 OVERALL STATISTICS",
        f"   Total Tokens Allocated: {result.total_tokens_allocated}",
        f"   Total Emergencies: {result.total_emergencies}",
        f"   Total Cancellations: {result.total_cancellations}",
        f"   Total No-Shows: {result.total_no_shows}",
        f"   Total Delays: {result.total_delays}",
        f"   Average Utilization: {result.average_utilization}%",
        "",
        "👨‍⚕️ DOCTOR SUMMARIES",
    ]
    
    for ds in result.doctor_summaries:
        summary_lines.extend([
            "",
            f"   {ds.doctor.name} ({ds.doctor.department})",
            f"   ├── Slots: {ds.total_slots}",
            f"   ├── Tokens: {ds.total_tokens_allocated}",
            f"   ├── Completed: {ds.total_completed}",
            f"   ├── Cancelled: {ds.total_cancelled}",
            f"   ├── No-Shows: {ds.total_no_shows}",
            f"   ├── Emergencies: {ds.emergency_count}",
            f"   └── Utilization: {ds.average_utilization}%",
        ])
    
    if result.reassignments:
        summary_lines.extend([
            "",
            "🔄 TOKEN REASSIGNMENTS",
        ])
        for r in result.reassignments:
            summary_lines.append(
                f"   • {r['token_number']}: {r['from_slot']} → {r['to_slot']} ({r['type']})"
            )
    
    summary_lines.extend([
        "",
        "=" * 60,
        f"Events Logged: {len(result.events)}",
        "=" * 60,
    ])
    
    return {
        "summary_text": "\n".join(summary_lines),
        "statistics": {
            "total_tokens": result.total_tokens_allocated,
            "emergencies": result.total_emergencies,
            "cancellations": result.total_cancellations,
            "no_shows": result.total_no_shows,
            "delays": result.total_delays,
            "avg_utilization": result.average_utilization
        },
        "doctors": [
            {
                "name": ds.doctor.name,
                "department": ds.doctor.department,
                "slots": ds.total_slots,
                "tokens": ds.total_tokens_allocated,
                "completed": ds.total_completed,
                "utilization": ds.average_utilization
            }
            for ds in result.doctor_summaries
        ],
        "reassignments": result.reassignments
    }
