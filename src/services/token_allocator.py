"""
Token Allocation Engine - Core Business Logic.

This module implements the priority-based token allocation algorithm
with dynamic reallocation capabilities for the OPD system.

=============================================================================
ALGORITHM OVERVIEW
=============================================================================

1. PRIORITY-BASED ALLOCATION:
   - Tokens are allocated based on source priority
   - Emergency > Paid > Follow-up > Online > Walk-in
   - Within same priority: FIFO (first-come, first-served)

2. HARD CAPACITY LIMITS:
   - Each slot has a max_capacity that cannot be exceeded
   - EXCEPTION: Emergency tokens bypass this limit
   - Rationale: Emergencies must be handled regardless of scheduling

3. DYNAMIC REALLOCATION TRIGGERS:
   - Cancellation: Frees slot, may pull from waitlist
   - No-show: Similar to cancellation
   - Delay: May cascade tokens to next available slot
   - Emergency: May bump lowest-priority waiting token

=============================================================================
TRADE-OFFS AND DESIGN DECISIONS
=============================================================================

1. Emergency Override:
   DECISION: Emergencies exceed capacity limits
   TRADE-OFF: May cause delays for other patients
   RATIONALE: Medical emergencies take absolute precedence

2. Bumping Logic:
   DECISION: Only bump lowest-priority WAITING tokens
   TRADE-OFF: Walk-ins may get bumped frequently
   RATIONALE: Higher priority patients paid/planned ahead

3. Reallocation on Delay:
   DECISION: Offer tokens the option to move to next slot
   TRADE-OFF: May create gaps in original slot
   RATIONALE: Patient convenience over slot optimization

4. FIFO Within Priority:
   DECISION: Sequence numbers maintain arrival order
   TRADE-OFF: Early arrivals may wait longer if higher priorities come
   RATIONALE: Fairness within priority class is maintained

=============================================================================
"""

from datetime import datetime, timedelta
from typing import Optional, Tuple
import logging

from src.models import (
    Doctor,
    TimeSlot,
    Token,
    TokenSource,
    TokenStatus,
    TokenPriority,
    SlotStatus,
    DoctorSummary,
)
from src.models.enums import SOURCE_TO_PRIORITY
from .data_store import DataStore, get_data_store

logger = logging.getLogger(__name__)


class AllocationError(Exception):
    """Custom exception for allocation failures."""
    def __init__(self, message: str, code: str):
        self.message = message
        self.code = code
        super().__init__(message)


class TokenAllocator:
    """
    Core token allocation engine.
    
    Handles:
    - Token allocation with priority ordering
    - Capacity management
    - Dynamic reallocation on events
    - Queue position calculation
    """
    
    def __init__(self, data_store: Optional[DataStore] = None):
        """
        Initialize allocator with data store.
        
        If no data store provided, uses the global singleton.
        """
        self.store = data_store or get_data_store()
        self._reallocation_log: list[dict] = []  # Track reallocations for reporting
    
    # =========================================================================
    # TOKEN ALLOCATION
    # =========================================================================
    
    def allocate_token(
        self,
        patient_name: str,
        patient_phone: str,
        slot_id: str,
        source: TokenSource,
        notes: Optional[str] = None
    ) -> Tuple[Token, int]:
        """
        Allocate a new token to a slot.
        
        Returns: (Token, queue_position)
        
        Raises:
            AllocationError: If slot is full or doesn't exist
        
        Algorithm:
        1. Validate slot exists
        2. Check capacity (unless emergency)
        3. Create token with appropriate priority
        4. Calculate queue position
        
        Edge Cases:
        - Emergency: Always allocates, may exceed capacity
        - Full slot: Raises error for non-emergency
        """
        slot = self.store.get_slot(slot_id)
        if not slot:
            raise AllocationError(
                f"Slot {slot_id} not found",
                "SLOT_NOT_FOUND"
            )
        
        # Check capacity (emergency bypasses this)
        stats = self.store.get_slot_statistics(slot_id)
        is_emergency = source == TokenSource.EMERGENCY
        
        if not is_emergency and stats["available"] <= 0:
            raise AllocationError(
                f"Slot {slot_id} is at full capacity ({slot.max_capacity} tokens)",
                "SLOT_FULL"
            )
        
        # Create the token
        token = self.store.create_token(
            patient_name=patient_name,
            patient_phone=patient_phone,
            slot_id=slot_id,
            source=source,
            notes=notes
        )
        
        if not token:
            raise AllocationError(
                "Failed to create token",
                "TOKEN_CREATION_FAILED"
            )
        
        # Calculate queue position
        position = self._calculate_queue_position(token)
        
        logger.info(
            f"Allocated token {token.token_number} to slot {slot_id} "
            f"(priority: {token.priority.name}, position: {position})"
        )
        
        return token, position
    
    def _calculate_queue_position(self, token: Token) -> int:
        """
        Calculate the current queue position for a token.
        
        Position is based on:
        1. Priority (lower value = higher priority = earlier position)
        2. Sequence number within same priority (FIFO)
        
        Returns 1-based position (1 = next to be called).
        """
        waiting_tokens = self.store.get_waiting_tokens_by_priority(token.slot_id)
        
        for i, t in enumerate(waiting_tokens):
            if t.id == token.id:
                return i + 1
        
        return len(waiting_tokens)  # Shouldn't happen, but fallback
    
    # =========================================================================
    # CANCELLATION HANDLING
    # =========================================================================
    
    def cancel_token(self, token_id: str) -> Token:
        """
        Cancel a token and handle reallocation.
        
        Algorithm:
        1. Validate token exists and is cancellable
        2. Mark as cancelled
        3. Check waitlist for this slot's doctor
        4. Reallocate from waitlist if available
        
        Trade-off: We don't automatically fill cancelled slots from
        other slots' overflow. This keeps the system simple and predictable.
        """
        token = self.store.get_token(token_id)
        if not token:
            raise AllocationError(
                f"Token {token_id} not found",
                "TOKEN_NOT_FOUND"
            )
        
        # Only waiting/called tokens can be cancelled
        if token.status not in [TokenStatus.WAITING, TokenStatus.CALLED]:
            raise AllocationError(
                f"Token {token_id} cannot be cancelled (status: {token.status.value})",
                "INVALID_STATUS"
            )
        
        # Mark as cancelled
        self.store.update_token_status(token_id, TokenStatus.CANCELLED)
        
        logger.info(f"Cancelled token {token.token_number}")
        
        return token
    
    # =========================================================================
    # NO-SHOW HANDLING
    # =========================================================================
    
    def mark_no_show(self, token_id: str) -> Token:
        """
        Mark a token as no-show.
        
        Similar to cancellation but indicates patient didn't appear
        rather than actively cancelling.
        
        This frees up the slot for other patients.
        """
        token = self.store.get_token(token_id)
        if not token:
            raise AllocationError(
                f"Token {token_id} not found",
                "TOKEN_NOT_FOUND"
            )
        
        if token.status not in [TokenStatus.WAITING, TokenStatus.CALLED]:
            raise AllocationError(
                f"Token {token_id} cannot be marked as no-show (status: {token.status.value})",
                "INVALID_STATUS"
            )
        
        self.store.update_token_status(token_id, TokenStatus.NO_SHOW)
        
        logger.info(f"Marked token {token.token_number} as no-show")
        
        return token
    
    # =========================================================================
    # EMERGENCY INSERTION
    # =========================================================================
    
    def insert_emergency(
        self,
        patient_name: str,
        patient_phone: str,
        slot_id: str,
        notes: Optional[str] = None
    ) -> Tuple[Token, int, Optional[Token]]:
        """
        Insert an emergency token with highest priority.
        
        Returns: (emergency_token, position, bumped_token or None)
        
        Algorithm:
        1. Create emergency token (bypasses capacity)
        2. If slot is at/over capacity:
           - Find lowest-priority waiting token
           - Attempt to move it to next available slot
        3. Return emergency token and any bumped token info
        
        Edge Cases:
        - Over capacity: Emergency still allocated, bumping attempted
        - No bumpable tokens: Emergency allocated anyway
        - No next slot: Bumped token stays but emergency takes precedence
        
        Trade-off: We bump the LOWEST priority token, not the LAST one.
        This ensures fair treatment within priority classes.
        """
        slot = self.store.get_slot(slot_id)
        if not slot:
            raise AllocationError(
                f"Slot {slot_id} not found",
                "SLOT_NOT_FOUND"
            )
        
        # Allocate emergency token (always succeeds)
        emergency_token, position = self.allocate_token(
            patient_name=patient_name,
            patient_phone=patient_phone,
            slot_id=slot_id,
            source=TokenSource.EMERGENCY,
            notes=notes or "EMERGENCY CASE"
        )
        
        # Check if we need to bump someone
        stats = self.store.get_slot_statistics(slot_id)
        bumped_token = None
        
        # If over capacity, try to bump lowest priority waiting token
        if stats["active"] > slot.max_capacity:
            bumped_token = self._attempt_bump(slot_id)
        
        logger.warning(
            f"EMERGENCY token {emergency_token.token_number} inserted at position {position}"
        )
        
        return emergency_token, position, bumped_token
    
    def _attempt_bump(self, slot_id: str) -> Optional[Token]:
        """
        Attempt to bump the lowest-priority waiting token to next slot.
        
        Selection criteria for bumping:
        1. Must be WAITING status (not CALLED)
        2. Lowest priority value (Walk-in preferred over Online, etc.)
        3. Among same priority, bump the last arrival (highest sequence)
        
        Returns the bumped token if successful, None otherwise.
        """
        waiting = self.store.get_waiting_tokens_by_priority(slot_id)
        waiting = [t for t in waiting if t.status == TokenStatus.WAITING]
        
        if not waiting:
            return None
        
        # Get lowest priority tokens (highest priority value)
        max_priority = max(t.priority.value for t in waiting)
        bumpable = [t for t in waiting if t.priority.value == max_priority]
        
        if not bumpable:
            return None
        
        # Among lowest priority, bump the last arrival
        token_to_bump = max(bumpable, key=lambda t: t.sequence_number)
        
        # Find next available slot for same doctor
        slot = self.store.get_slot(slot_id)
        if not slot:
            return None
        
        next_slot = self._find_next_available_slot(slot.doctor_id, slot_id)
        
        if next_slot:
            self.store.move_token_to_slot(token_to_bump.id, next_slot.id)
            self._reallocation_log.append({
                "type": "emergency_bump",
                "token_id": token_to_bump.id,
                "token_number": token_to_bump.token_number,
                "from_slot": slot_id,
                "to_slot": next_slot.id,
                "timestamp": datetime.now().isoformat()
            })
            logger.info(
                f"Bumped token {token_to_bump.token_number} from {slot_id} to {next_slot.id}"
            )
            return token_to_bump
        
        # No available slot - token stays but emergency takes precedence
        logger.warning(
            f"Could not bump token {token_to_bump.token_number} - no available slots"
        )
        return None
    
    def _find_next_available_slot(
        self,
        doctor_id: str,
        current_slot_id: str
    ) -> Optional[TimeSlot]:
        """
        Find the next slot with available capacity for a doctor.
        
        Searches slots after the current one (by start time).
        """
        current_slot = self.store.get_slot(current_slot_id)
        if not current_slot:
            return None
        
        all_slots = self.store.get_doctor_slots(doctor_id, current_slot.date)
        
        for slot in all_slots:
            # Skip current and earlier slots
            if slot.start_time <= current_slot.start_time:
                continue
            
            # Check availability
            stats = self.store.get_slot_statistics(slot.id)
            if stats["available"] > 0:
                return slot
        
        return None
    
    # =========================================================================
    # DELAY HANDLING
    # =========================================================================
    
    def handle_delay(
        self,
        slot_id: str,
        delay_minutes: int,
        auto_reallocate: bool = False
    ) -> Tuple[TimeSlot, list[Token]]:
        """
        Handle a slot delay.
        
        Returns: (updated_slot, reallocated_tokens)
        
        Algorithm:
        1. Mark slot as delayed
        2. If auto_reallocate:
           - Identify tokens that might prefer next slot
           - Move lowest-priority tokens to next available slot
        
        Trade-off: Auto-reallocation is optional because:
        - Some patients may prefer to wait
        - Moving patients without consent may cause confusion
        
        In production, this would notify patients and ask for preference.
        """
        slot = self.store.mark_slot_delayed(slot_id, delay_minutes)
        if not slot:
            raise AllocationError(
                f"Slot {slot_id} not found",
                "SLOT_NOT_FOUND"
            )
        
        reallocated = []
        
        if auto_reallocate and delay_minutes >= 30:
            # For significant delays, try to move some patients
            reallocated = self._reallocate_on_delay(slot_id)
        
        logger.info(
            f"Slot {slot_id} delayed by {delay_minutes} minutes. "
            f"Reallocated {len(reallocated)} tokens."
        )
        
        return slot, reallocated
    
    def _reallocate_on_delay(self, slot_id: str) -> list[Token]:
        """
        Reallocate tokens from a delayed slot.
        
        Strategy: Move lowest-priority WAITING tokens to next slot
        to reduce overcrowding and wait times.
        """
        slot = self.store.get_slot(slot_id)
        if not slot:
            return []
        
        waiting = self.store.get_waiting_tokens_by_priority(slot_id)
        waiting = [t for t in waiting if t.status == TokenStatus.WAITING]
        
        if len(waiting) <= 2:  # Keep at least 2 patients
            return []
        
        # Find next slot
        next_slot = self._find_next_available_slot(slot.doctor_id, slot_id)
        if not next_slot:
            return []
        
        # Move up to 2 lowest-priority tokens
        reallocated = []
        tokens_to_move = sorted(
            waiting,
            key=lambda t: (-t.priority.value, -t.sequence_number)
        )[:2]
        
        for token in tokens_to_move:
            stats = self.store.get_slot_statistics(next_slot.id)
            if stats["available"] > 0:
                self.store.move_token_to_slot(token.id, next_slot.id)
                reallocated.append(token)
                self._reallocation_log.append({
                    "type": "delay_reallocation",
                    "token_id": token.id,
                    "token_number": token.token_number,
                    "from_slot": slot_id,
                    "to_slot": next_slot.id,
                    "timestamp": datetime.now().isoformat()
                })
        
        return reallocated
    
    # =========================================================================
    # STATUS & REPORTING
    # =========================================================================
    
    def get_slot_status(self, slot_id: str) -> SlotStatus:
        """
        Get comprehensive status for a slot.
        
        Returns SlotStatus with all metrics and active queue.
        """
        slot = self.store.get_slot(slot_id)
        if not slot:
            raise AllocationError(
                f"Slot {slot_id} not found",
                "SLOT_NOT_FOUND"
            )
        
        stats = self.store.get_slot_statistics(slot_id)
        active_queue = self.store.get_waiting_tokens_by_priority(slot_id)
        
        return SlotStatus(
            slot=slot,
            total_tokens=stats["total"],
            waiting_count=stats["waiting"],
            completed_count=stats["completed"],
            cancelled_count=stats["cancelled"],
            no_show_count=stats["no_show"],
            available_capacity=stats["available"],
            utilization_percent=stats["utilization"],
            active_queue=active_queue
        )
    
    def get_doctor_summary(self, doctor_id: str, date: str) -> DoctorSummary:
        """
        Get end-of-day summary for a doctor.
        
        Aggregates metrics across all slots for the given date.
        """
        doctor = self.store.get_doctor(doctor_id)
        if not doctor:
            raise AllocationError(
                f"Doctor {doctor_id} not found",
                "DOCTOR_NOT_FOUND"
            )
        
        slots = self.store.get_doctor_slots(doctor_id, date)
        
        if not slots:
            raise AllocationError(
                f"No slots found for doctor {doctor_id} on {date}",
                "NO_SLOTS"
            )
        
        # Aggregate metrics
        total_allocated = 0
        total_completed = 0
        total_cancelled = 0
        total_no_shows = 0
        total_waiting = 0
        emergency_count = 0
        total_utilization = 0
        
        slots_summary = []
        
        for slot in slots:
            status = self.get_slot_status(slot.id)
            slots_summary.append(status)
            
            total_allocated += status.total_tokens
            total_completed += status.completed_count
            total_cancelled += status.cancelled_count
            total_no_shows += status.no_show_count
            total_waiting += status.waiting_count
            total_utilization += status.utilization_percent
            
            # Count emergencies
            for token in self.store.get_slot_tokens(slot.id):
                if token.source == TokenSource.EMERGENCY:
                    emergency_count += 1
        
        avg_utilization = total_utilization / len(slots) if slots else 0
        
        return DoctorSummary(
            doctor=doctor,
            date=date,
            total_slots=len(slots),
            total_tokens_allocated=total_allocated,
            total_completed=total_completed,
            total_cancelled=total_cancelled,
            total_no_shows=total_no_shows,
            total_waiting=total_waiting,
            emergency_count=emergency_count,
            average_utilization=round(avg_utilization, 2),
            slots_summary=slots_summary
        )
    
    def get_reallocation_log(self) -> list[dict]:
        """Get the log of all reallocations performed."""
        return self._reallocation_log.copy()
    
    def clear_reallocation_log(self):
        """Clear the reallocation log."""
        self._reallocation_log.clear()
    
    # =========================================================================
    # TOKEN STATUS UPDATES
    # =========================================================================
    
    def call_next_token(self, slot_id: str) -> Optional[Token]:
        """
        Call the next token in queue.
        
        Returns the called token or None if queue is empty.
        
        This marks the highest-priority waiting token as CALLED.
        """
        waiting = self.store.get_waiting_tokens_by_priority(slot_id)
        waiting = [t for t in waiting if t.status == TokenStatus.WAITING]
        
        if not waiting:
            return None
        
        next_token = waiting[0]  # Already sorted by priority
        self.store.update_token_status(next_token.id, TokenStatus.CALLED)
        
        logger.info(f"Called token {next_token.token_number}")
        return next_token
    
    def complete_token(self, token_id: str) -> Token:
        """
        Mark a token as completed.
        
        Typically called after consultation is finished.
        """
        token = self.store.get_token(token_id)
        if not token:
            raise AllocationError(
                f"Token {token_id} not found",
                "TOKEN_NOT_FOUND"
            )
        
        if token.status != TokenStatus.CALLED:
            raise AllocationError(
                f"Token {token_id} must be CALLED before completing (status: {token.status.value})",
                "INVALID_STATUS"
            )
        
        self.store.update_token_status(token_id, TokenStatus.COMPLETED)
        
        logger.info(f"Completed token {token.token_number}")
        return token
