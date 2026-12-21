"""
Enumerations for the OPD Token Allocation System.

These enums define the core categorizations used throughout the system:
- Token sources (how a patient requested a token)
- Token statuses (lifecycle states)
- Token priorities (allocation order)
"""

from enum import Enum


class TokenSource(str, Enum):
    """
    Source of token request.
    
    This determines the default priority of a token unless overridden.
    Emergency is the highest priority, followed by paid priority patients.
    """
    EMERGENCY = "emergency"      # Highest priority - immediate attention needed
    PAID_PRIORITY = "paid"       # Paid for priority access
    FOLLOW_UP = "follow_up"      # Returning patients with scheduled follow-up
    ONLINE = "online"            # Booked online in advance
    WALK_IN = "walk_in"          # Walk-in patients at OPD desk


class TokenStatus(str, Enum):
    """
    Lifecycle status of a token.
    
    State transitions:
    - WAITING -> CALLED -> COMPLETED (normal flow)
    - WAITLISTED -> WAITING (a seat frees up in a full slot)
    - WAITLISTED/WAITING/CALLED -> CANCELLED (patient cancels)
    - WAITING/CALLED -> NO_SHOW (patient doesn't appear)
    """
    WAITLISTED = "waitlisted"    # Slot was full; waiting for a seat to free up
    WAITING = "waiting"          # Token issued, patient waiting
    CALLED = "called"            # Patient called to consultation room
    COMPLETED = "completed"      # Consultation finished
    CANCELLED = "cancelled"      # Token cancelled by patient or system
    NO_SHOW = "no_show"          # Patient didn't show up when called


class TokenPriority(int, Enum):
    """
    Priority levels for token allocation.
    
    LOWER NUMBER = HIGHER PRIORITY
    
    This ordering ensures:
    1. Emergency patients are always seen first
    2. Paid priority patients get expedited service
    3. Follow-up patients (existing relationship) come next
    4. Online bookings (planned) before walk-ins
    5. Walk-ins are served on best-effort basis
    
    Trade-off: This may cause long waits for walk-in patients during busy times.
    This is acceptable as they didn't plan ahead and emergency/paid patients
    have legitimate reasons for priority.
    """
    EMERGENCY = 1       # Life-threatening or urgent cases
    PAID_PRIORITY = 2   # Patients who paid for priority
    FOLLOW_UP = 3       # Returning patients
    ONLINE = 4          # Pre-booked online
    WALK_IN = 5         # No prior booking


# Mapping from source to default priority
SOURCE_TO_PRIORITY: dict[TokenSource, TokenPriority] = {
    TokenSource.EMERGENCY: TokenPriority.EMERGENCY,
    TokenSource.PAID_PRIORITY: TokenPriority.PAID_PRIORITY,
    TokenSource.FOLLOW_UP: TokenPriority.FOLLOW_UP,
    TokenSource.ONLINE: TokenPriority.ONLINE,
    TokenSource.WALK_IN: TokenPriority.WALK_IN,
}
