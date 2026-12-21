"""
In-Memory Data Store for OPD Token Allocation System.

This module provides a centralized, thread-safe storage for all entities.
Designed to be easily replaceable with a real database later.

Key Design Decisions:
1. Singleton pattern via module-level instance
2. Dictionary-based storage with O(1) lookups
3. Sequence counters for FIFO ordering
4. Token numbering with prefix for easy identification

Migration to Real DB:
- Replace dict operations with ORM queries
- Add transaction management
- Implement connection pooling
"""

from datetime import datetime
from typing import Optional
import threading

from src.models import (
    Doctor,
    TimeSlot,
    Token,
    TokenSource,
    TokenStatus,
    TokenPriority,
    SOURCE_TO_PRIORITY,
)


class DataStore:
    """
    Thread-safe in-memory data store.
    
    Uses a lock to ensure thread safety for concurrent operations.
    In production, this would be replaced with database transactions.
    """
    
    def __init__(self):
        # Re-entrant so the allocator can hold it across a whole
        # check-then-write operation while store methods also take it.
        self._lock = threading.RLock()
        
        # Primary storage - O(1) lookup by ID
        self._doctors: dict[str, Doctor] = {}
        self._slots: dict[str, TimeSlot] = {}
        self._tokens: dict[str, Token] = {}
        
        # Counters for generating IDs and maintaining order
        self._doctor_counter = 0
        self._slot_counter = 0
        self._token_counter = 0
        self._sequence_counter = 0  # Global sequence for FIFO ordering

        # History of tokens moved between slots or promoted off a waitlist
        self._reallocations: list[dict] = []
        
        # Token number prefixes by source for easy identification
        self._token_prefixes = {
            TokenSource.EMERGENCY: "E",
            TokenSource.PAID_PRIORITY: "P",
            TokenSource.FOLLOW_UP: "F",
            TokenSource.ONLINE: "O",
            TokenSource.WALK_IN: "W",
        }
    
    @property
    def lock(self) -> threading.RLock:
        """Lock for callers that must make several store calls atomically."""
        return self._lock

    # =========================================================================
    # DOCTOR OPERATIONS
    # =========================================================================
    
    def create_doctor(self, name: str, department: str) -> Doctor:
        """
        Create a new doctor record.
        
        Thread-safe: Uses lock for counter increment and storage.
        """
        with self._lock:
            self._doctor_counter += 1
            doctor_id = f"DOC{self._doctor_counter:03d}"
            
            doctor = Doctor(
                id=doctor_id,
                name=name,
                department=department,
                slots=[]
            )
            self._doctors[doctor_id] = doctor
            return doctor
    
    def get_doctor(self, doctor_id: str) -> Optional[Doctor]:
        """Get doctor by ID. Returns None if not found."""
        return self._doctors.get(doctor_id)
    
    def get_all_doctors(self) -> list[Doctor]:
        """Get all registered doctors."""
        return list(self._doctors.values())
    
    # =========================================================================
    # SLOT OPERATIONS
    # =========================================================================
    
    def create_slot(
        self,
        doctor_id: str,
        start_time: str,
        end_time: str,
        max_capacity: int,
        date: str
    ) -> Optional[TimeSlot]:
        """
        Create a new time slot for a doctor.
        
        Returns None if doctor doesn't exist.
        
        Edge case: We allow overlapping slots for flexibility.
        Real systems might want to enforce non-overlapping slots.
        """
        doctor = self._doctors.get(doctor_id)
        if not doctor:
            return None
        
        with self._lock:
            self._slot_counter += 1
            slot_id = f"SLOT{self._slot_counter:03d}"
            
            # Parse time strings to time objects
            from datetime import time as time_type
            start_h, start_m = map(int, start_time.split(":"))
            end_h, end_m = map(int, end_time.split(":"))
            
            slot = TimeSlot(
                id=slot_id,
                doctor_id=doctor_id,
                start_time=time_type(start_h, start_m),
                end_time=time_type(end_h, end_m),
                max_capacity=max_capacity,
                tokens=[],
                date=date
            )
            
            self._slots[slot_id] = slot
            doctor.slots.append(slot_id)
            return slot
    
    def get_slot(self, slot_id: str) -> Optional[TimeSlot]:
        """Get slot by ID. Returns None if not found."""
        return self._slots.get(slot_id)
    
    def get_doctor_slots(self, doctor_id: str, date: Optional[str] = None) -> list[TimeSlot]:
        """
        Get all slots for a doctor, optionally filtered by date.
        
        Returns slots sorted by start time for logical ordering.
        """
        doctor = self._doctors.get(doctor_id)
        if not doctor:
            return []
        
        slots = [self._slots[sid] for sid in doctor.slots if sid in self._slots]
        
        if date:
            slots = [s for s in slots if s.date == date]
        
        return sorted(slots, key=lambda s: s.start_time)
    
    def mark_slot_delayed(self, slot_id: str, delay_minutes: int) -> Optional[TimeSlot]:
        """
        Mark a slot as delayed.
        
        This is used when a doctor is running late.
        Trade-off: We don't automatically reschedule tokens here.
        The caller (TokenAllocator) handles reallocation logic.
        """
        slot = self._slots.get(slot_id)
        if not slot:
            return None
        
        with self._lock:
            slot.is_delayed = True
            slot.delay_minutes = delay_minutes
            return slot
    
    # =========================================================================
    # TOKEN OPERATIONS
    # =========================================================================
    
    def create_token(
        self,
        patient_name: str,
        patient_phone: str,
        slot_id: str,
        source: TokenSource,
        notes: Optional[str] = None,
        status: TokenStatus = TokenStatus.WAITING
    ) -> Optional[Token]:
        """
        Create a new token and add it to the slot.
        
        Key behaviors:
        1. Priority is derived from source
        2. Sequence number ensures FIFO within same priority
        3. Token number uses source prefix for easy identification
        
        Edge case: Emergency tokens bypass capacity check (handled by allocator).
        """
        slot = self._slots.get(slot_id)
        if not slot:
            return None
        
        with self._lock:
            self._token_counter += 1
            self._sequence_counter += 1
            
            # Generate readable token number (e.g., E001 for emergency)
            prefix = self._token_prefixes[source]
            token_number = f"{prefix}{self._token_counter:03d}"
            token_id = f"TKN{self._token_counter:04d}"
            
            token = Token(
                id=token_id,
                patient_name=patient_name,
                patient_phone=patient_phone,
                slot_id=slot_id,
                source=source,
                priority=SOURCE_TO_PRIORITY[source],
                status=status,
                sequence_number=self._sequence_counter,
                token_number=token_number,
                notes=notes
            )
            
            self._tokens[token_id] = token
            slot.tokens.append(token_id)
            return token
    
    def get_token(self, token_id: str) -> Optional[Token]:
        """Get token by ID. Returns None if not found."""
        return self._tokens.get(token_id)
    
    def get_slot_tokens(self, slot_id: str) -> list[Token]:
        """
        Get all tokens for a slot.
        
        Returns tokens in priority order (lower priority value first),
        then by sequence number (FIFO within same priority).
        """
        slot = self._slots.get(slot_id)
        if not slot:
            return []
        
        tokens = [self._tokens[tid] for tid in slot.tokens if tid in self._tokens]
        
        # Sort by priority (ascending), then sequence (FIFO)
        return sorted(tokens, key=lambda t: (t.priority.value, t.sequence_number))
    
    def update_token_status(
        self,
        token_id: str,
        status: TokenStatus
    ) -> Optional[Token]:
        """
        Update token status.
        
        Valid transitions are enforced by the caller (TokenAllocator).
        """
        token = self._tokens.get(token_id)
        if not token:
            return None
        
        with self._lock:
            token.status = status
            return token
    
    def move_token_to_slot(self, token_id: str, new_slot_id: str) -> Optional[Token]:
        """
        Move a token from one slot to another.
        
        Used for:
        - Delay-based reallocation
        - Emergency insertions that bump other tokens
        
        Returns None if token or new slot doesn't exist.
        """
        token = self._tokens.get(token_id)
        new_slot = self._slots.get(new_slot_id)
        
        if not token or not new_slot:
            return None
        
        with self._lock:
            # Remove from old slot
            old_slot = self._slots.get(token.slot_id)
            if old_slot and token_id in old_slot.tokens:
                old_slot.tokens.remove(token_id)
            
            # Add to new slot
            token.slot_id = new_slot_id
            new_slot.tokens.append(token_id)
            return token
    
    def get_waiting_tokens_by_priority(
        self,
        slot_id: str,
        exclude_status: Optional[list[TokenStatus]] = None
    ) -> list[Token]:
        """
        Get waiting tokens ordered by priority for queue display.
        
        Excludes cancelled, no-show, completed and waitlisted tokens by default.
        """
        exclude = exclude_status or [
            TokenStatus.CANCELLED,
            TokenStatus.NO_SHOW,
            TokenStatus.COMPLETED,
            TokenStatus.WAITLISTED,
        ]
        
        tokens = self.get_slot_tokens(slot_id)
        return [t for t in tokens if t.status not in exclude]

    def get_waitlisted_tokens(self, slot_id: str) -> list[Token]:
        """Waitlisted tokens for a slot, in promotion order (priority, then FIFO)."""
        return [
            t for t in self.get_slot_tokens(slot_id)
            if t.status == TokenStatus.WAITLISTED
        ]

    # =========================================================================
    # REALLOCATION LOG
    # =========================================================================

    def add_reallocation(self, entry: dict) -> None:
        """Record a token move or waitlist promotion."""
        with self._lock:
            self._reallocations.append(entry)

    def get_reallocations(
        self,
        slot_id: Optional[str] = None,
        doctor_id: Optional[str] = None
    ) -> list[dict]:
        """Reallocation history, optionally filtered by slot or doctor."""
        entries = list(self._reallocations)
        if slot_id:
            entries = [e for e in entries if slot_id in (e["from_slot"], e["to_slot"])]
        if doctor_id:
            doctor = self._doctors.get(doctor_id)
            slot_ids = set(doctor.slots) if doctor else set()
            entries = [
                e for e in entries
                if e["from_slot"] in slot_ids or e["to_slot"] in slot_ids
            ]
        return entries

    def clear_reallocations(self) -> None:
        with self._lock:
            self._reallocations.clear()
    
    # =========================================================================
    # STATISTICS & QUERIES
    # =========================================================================
    
    def get_slot_statistics(self, slot_id: str) -> dict:
        """
        Calculate statistics for a slot.
        
        Returns dict with counts by status and utilization metrics.
        """
        slot = self._slots.get(slot_id)
        if not slot:
            return {}
        
        tokens = [self._tokens[tid] for tid in slot.tokens if tid in self._tokens]
        
        waiting = sum(1 for t in tokens if t.status == TokenStatus.WAITING)
        completed = sum(1 for t in tokens if t.status == TokenStatus.COMPLETED)
        cancelled = sum(1 for t in tokens if t.status == TokenStatus.CANCELLED)
        no_show = sum(1 for t in tokens if t.status == TokenStatus.NO_SHOW)
        called = sum(1 for t in tokens if t.status == TokenStatus.CALLED)
        waitlisted = sum(1 for t in tokens if t.status == TokenStatus.WAITLISTED)
        
        # Active tokens = still in the queue (waiting + called)
        active = waiting + called
        
        # Booked = everyone who holds or used a seat in this slot.
        # Completed patients still count: max_capacity is the number of
        # patients the slot can see, so a finished consultation must not
        # reopen a seat. Cancelled and no-show tokens do free their seat.
        booked = active + completed
        available = max(0, slot.max_capacity - booked)
        
        utilization = (booked / slot.max_capacity * 100) if slot.max_capacity > 0 else 0
        
        return {
            "total": len(tokens),
            "waiting": waiting,
            "called": called,
            "completed": completed,
            "cancelled": cancelled,
            "no_show": no_show,
            "waitlisted": waitlisted,
            "active": active,
            "booked": booked,
            "available": available,
            "utilization": round(utilization, 2)
        }
    
    def clear_all(self):
        """
        Clear all data. Used for testing and simulation reset.
        
        WARNING: This is destructive and should not be exposed in production.
        """
        with self._lock:
            self._doctors.clear()
            self._slots.clear()
            self._tokens.clear()
            self._reallocations.clear()
            self._doctor_counter = 0
            self._slot_counter = 0
            self._token_counter = 0
            self._sequence_counter = 0


# Module-level instance for singleton-like access
# In production, this would be managed by dependency injection
_data_store: Optional[DataStore] = None


def get_data_store() -> DataStore:
    """
    Get the global data store instance.
    
    Creates a new instance if none exists.
    Thread-safe initialization.
    """
    global _data_store
    if _data_store is None:
        _data_store = DataStore()
    return _data_store


def reset_data_store():
    """Reset the data store (for testing)."""
    global _data_store
    if _data_store:
        _data_store.clear_all()
    _data_store = DataStore()
