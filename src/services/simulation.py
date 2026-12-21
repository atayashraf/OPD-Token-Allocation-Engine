"""
OPD Day Simulation Module.

This module simulates a complete OPD day with:
- Multiple doctors
- Multiple time slots per doctor
- Mixed token sources (online, walk-in, paid, follow-up)
- Dynamic events (cancellations, no-shows, delays, emergencies)

Purpose:
- Demonstrate the token allocation system in action
- Test edge cases and priority handling
- Provide realistic usage scenarios

The simulation follows a realistic timeline of events throughout
a hospital OPD day, including unexpected situations.
"""

import random
from datetime import datetime, timedelta
from typing import Optional

from src.models import (
    Doctor,
    TimeSlot,
    Token,
    TokenSource,
    TokenStatus,
    DoctorSummary,
    SimulationEvent,
    SimulationResult,
)
from src.services.data_store import DataStore, reset_data_store, get_data_store
from src.services.token_allocator import TokenAllocator, AllocationError


class OPDSimulator:
    """
    Simulates a complete OPD day with realistic scenarios.
    
    Simulation includes:
    1. Setup phase: Create doctors and slots
    2. Pre-booking phase: Online bookings made in advance
    3. Morning rush: Walk-ins and follow-ups
    4. Mid-day events: Cancellations, delays
    5. Afternoon: Emergencies, more patients
    6. End of day: Summary and statistics
    """
    
    def __init__(self):
        self.store: DataStore = None
        self.allocator: TokenAllocator = None
        self.events: list[SimulationEvent] = []
        self.simulation_date = datetime.now().strftime("%Y-%m-%d")
        
        # Realistic patient names for simulation
        self.patient_names = [
            "Rahul Sharma", "Priya Patel", "Amit Kumar", "Sneha Reddy",
            "Vikram Singh", "Anjali Mehta", "Rajesh Gupta", "Meera Nair",
            "Suresh Iyer", "Kavita Joshi", "Arun Verma", "Deepa Shah",
            "Sanjay Das", "Lakshmi Rao", "Vijay Chopra", "Sunita Malhotra",
            "Ramesh Pandey", "Geeta Saxena", "Mohan Pillai", "Anita Desai",
            "Kiran Bhat", "Pooja Kulkarni", "Naveen Menon", "Ritu Agarwal",
            "Prakash Hegde", "Shweta Mishra", "Dinesh Thakur", "Neha Banerjee",
            "Ashok Shetty", "Divya Naidu"
        ]
        self._name_index = 0
    
    def _get_next_patient(self) -> tuple[str, str]:
        """Get next patient name and generate phone number."""
        name = self.patient_names[self._name_index % len(self.patient_names)]
        self._name_index += 1
        phone = f"98{random.randint(10000000, 99999999)}"
        return name, phone
    
    def _log_event(
        self,
        event_type: str,
        description: str,
        token_id: Optional[str] = None,
        slot_id: Optional[str] = None
    ):
        """Log a simulation event."""
        event = SimulationEvent(
            timestamp=datetime.now(),
            event_type=event_type,
            description=description,
            token_id=token_id,
            slot_id=slot_id
        )
        self.events.append(event)
    
    def setup_doctors_and_slots(self):
        """
        Setup phase: Create doctors with time slots.
        
        Creates 3 doctors with realistic OPD schedules:
        - Dr. Sharma: General Medicine, 4 slots
        - Dr. Patel: Cardiology, 3 slots
        - Dr. Kumar: Orthopedics, 3 slots
        """
        # Reset data store for fresh simulation
        reset_data_store()
        self.store = get_data_store()
        self.allocator = TokenAllocator(self.store)
        
        self._log_event("SETUP", "Starting OPD simulation setup")
        
        # Doctor 1: General Medicine (high volume)
        doc1 = self.store.create_doctor("Dr. Anil Sharma", "General Medicine")
        self.store.create_slot(doc1.id, "09:00", "10:00", 10, self.simulation_date)
        self.store.create_slot(doc1.id, "10:00", "11:00", 10, self.simulation_date)
        self.store.create_slot(doc1.id, "11:00", "12:00", 10, self.simulation_date)
        self.store.create_slot(doc1.id, "14:00", "15:00", 8, self.simulation_date)
        self._log_event("SETUP", f"Created {doc1.name} with 4 slots (capacity: 38)")
        
        # Doctor 2: Cardiology (medium volume)
        doc2 = self.store.create_doctor("Dr. Meena Patel", "Cardiology")
        self.store.create_slot(doc2.id, "09:30", "10:30", 8, self.simulation_date)
        self.store.create_slot(doc2.id, "10:30", "11:30", 8, self.simulation_date)
        self.store.create_slot(doc2.id, "15:00", "16:00", 6, self.simulation_date)
        self._log_event("SETUP", f"Created {doc2.name} with 3 slots (capacity: 22)")
        
        # Doctor 3: Orthopedics (medium volume)
        doc3 = self.store.create_doctor("Dr. Rajiv Kumar", "Orthopedics")
        self.store.create_slot(doc3.id, "10:00", "11:00", 8, self.simulation_date)
        self.store.create_slot(doc3.id, "11:00", "12:00", 8, self.simulation_date)
        self.store.create_slot(doc3.id, "14:30", "15:30", 8, self.simulation_date)
        self._log_event("SETUP", f"Created {doc3.name} with 3 slots (capacity: 24)")
        
        return self.store.get_all_doctors()
    
    def simulate_online_bookings(self):
        """
        Simulate online bookings made in advance.
        
        Online bookings typically fill 30-50% of capacity.
        These patients get ONLINE priority (4th tier).
        """
        self._log_event("PHASE", "=== ONLINE BOOKINGS PHASE ===")
        
        doctors = self.store.get_all_doctors()
        online_count = 0
        
        for doctor in doctors:
            slots = self.store.get_doctor_slots(doctor.id, self.simulation_date)
            
            for slot in slots:
                # Book 30-50% of capacity online
                num_online = random.randint(
                    int(slot.max_capacity * 0.3),
                    int(slot.max_capacity * 0.5)
                )
                
                for _ in range(num_online):
                    name, phone = self._get_next_patient()
                    try:
                        token, pos = self.allocator.allocate_token(
                            patient_name=name,
                            patient_phone=phone,
                            slot_id=slot.id,
                            source=TokenSource.ONLINE
                        )
                        online_count += 1
                        self._log_event(
                            "ONLINE_BOOKING",
                            f"{name} booked online for {doctor.name} ({slot.start_time})",
                            token.id,
                            slot.id
                        )
                    except AllocationError:
                        pass  # Slot full, move on
        
        self._log_event("PHASE", f"Online bookings complete: {online_count} tokens")
        return online_count
    
    def simulate_morning_rush(self):
        """
        Simulate morning walk-ins and follow-ups.
        
        Morning typically sees:
        - Follow-up patients (scheduled returns)
        - Early walk-ins
        - Some paid priority patients
        """
        self._log_event("PHASE", "=== MORNING RUSH PHASE ===")
        
        doctors = self.store.get_all_doctors()
        tokens_added = {"walk_in": 0, "follow_up": 0, "paid": 0}
        
        for doctor in doctors:
            slots = self.store.get_doctor_slots(doctor.id, self.simulation_date)
            morning_slots = [s for s in slots if s.start_time.hour < 12]
            
            for slot in morning_slots:
                stats = self.store.get_slot_statistics(slot.id)
                
                # Add 2-4 follow-ups per slot
                for _ in range(random.randint(2, 4)):
                    if stats["available"] > 0:
                        name, phone = self._get_next_patient()
                        try:
                            token, pos = self.allocator.allocate_token(
                                patient_name=name,
                                patient_phone=phone,
                                slot_id=slot.id,
                                source=TokenSource.FOLLOW_UP
                            )
                            tokens_added["follow_up"] += 1
                            self._log_event(
                                "FOLLOW_UP",
                                f"{name} - follow-up visit for {doctor.name}",
                                token.id,
                                slot.id
                            )
                        except AllocationError:
                            break
                
                # Add walk-ins to fill remaining capacity
                stats = self.store.get_slot_statistics(slot.id)
                walk_in_count = min(stats["available"], random.randint(2, 4))
                
                for _ in range(walk_in_count):
                    name, phone = self._get_next_patient()
                    try:
                        token, pos = self.allocator.allocate_token(
                            patient_name=name,
                            patient_phone=phone,
                            slot_id=slot.id,
                            source=TokenSource.WALK_IN
                        )
                        tokens_added["walk_in"] += 1
                        self._log_event(
                            "WALK_IN",
                            f"{name} - walk-in for {doctor.name}",
                            token.id,
                            slot.id
                        )
                    except AllocationError:
                        break
                
                # Occasional paid priority patient
                if random.random() < 0.3:
                    stats = self.store.get_slot_statistics(slot.id)
                    if stats["available"] > 0:
                        name, phone = self._get_next_patient()
                        try:
                            token, pos = self.allocator.allocate_token(
                                patient_name=name,
                                patient_phone=phone,
                                slot_id=slot.id,
                                source=TokenSource.PAID_PRIORITY,
                                notes="Paid priority service"
                            )
                            tokens_added["paid"] += 1
                            self._log_event(
                                "PAID_PRIORITY",
                                f"{name} - paid priority for {doctor.name}",
                                token.id,
                                slot.id
                            )
                        except AllocationError:
                            pass
        
        self._log_event(
            "PHASE",
            f"Morning rush complete: {sum(tokens_added.values())} tokens "
            f"(Follow-up: {tokens_added['follow_up']}, Walk-in: {tokens_added['walk_in']}, "
            f"Paid: {tokens_added['paid']})"
        )
        return tokens_added
    
    def simulate_cancellations_and_no_shows(self):
        """
        Simulate realistic cancellations and no-shows.
        
        Typically 10-15% of tokens are cancelled or no-show.
        Walk-ins and online bookings have higher cancellation rates.
        """
        self._log_event("PHASE", "=== CANCELLATIONS & NO-SHOWS ===")
        
        cancelled = 0
        no_shows = 0
        
        doctors = self.store.get_all_doctors()
        
        for doctor in doctors:
            slots = self.store.get_doctor_slots(doctor.id, self.simulation_date)
            
            for slot in slots:
                tokens = self.store.get_slot_tokens(slot.id)
                waiting_tokens = [t for t in tokens if t.status == TokenStatus.WAITING]
                
                for token in waiting_tokens:
                    # Higher cancellation rate for walk-ins (15%) and online (10%)
                    cancel_chance = 0.05
                    if token.source == TokenSource.WALK_IN:
                        cancel_chance = 0.15
                    elif token.source == TokenSource.ONLINE:
                        cancel_chance = 0.10
                    
                    if random.random() < cancel_chance:
                        self.allocator.cancel_token(token.id)
                        cancelled += 1
                        self._log_event(
                            "CANCELLATION",
                            f"{token.patient_name} cancelled ({token.source.value})",
                            token.id,
                            slot.id
                        )
                    elif random.random() < 0.05:  # 5% no-show rate
                        self.allocator.mark_no_show(token.id)
                        no_shows += 1
                        self._log_event(
                            "NO_SHOW",
                            f"{token.patient_name} did not show up",
                            token.id,
                            slot.id
                        )
        
        self._log_event(
            "PHASE",
            f"Cancellations/No-shows complete: {cancelled} cancelled, {no_shows} no-shows"
        )
        return cancelled, no_shows
    
    def simulate_delays(self):
        """
        Simulate doctor delays.
        
        Delays can happen due to:
        - Previous procedures running long
        - Emergency interventions
        - Administrative reasons
        """
        self._log_event("PHASE", "=== DELAYS PHASE ===")
        
        delays = 0
        doctors = self.store.get_all_doctors()
        
        # Randomly delay one slot for one doctor
        doctor = random.choice(doctors)
        slots = self.store.get_doctor_slots(doctor.id, self.simulation_date)
        
        if slots:
            slot_to_delay = random.choice(slots[:-1])  # Don't delay last slot
            delay_minutes = random.choice([15, 20, 30, 45])
            
            slot, reallocated = self.allocator.handle_delay(
                slot_id=slot_to_delay.id,
                delay_minutes=delay_minutes,
                auto_reallocate=True
            )
            delays += 1
            
            self._log_event(
                "DELAY",
                f"{doctor.name}'s slot ({slot_to_delay.start_time}) delayed by {delay_minutes} mins. "
                f"{len(reallocated)} tokens reallocated.",
                slot_id=slot_to_delay.id
            )
        
        self._log_event("PHASE", f"Delays phase complete: {delays} delays")
        return delays
    
    def simulate_emergencies(self):
        """
        Simulate emergency patient arrivals.
        
        Emergencies:
        - Arrive unpredictably
        - Take highest priority
        - May bump other patients
        """
        self._log_event("PHASE", "=== EMERGENCIES PHASE ===")
        
        emergencies = 0
        emergency_notes = [
            "Chest pain - possible cardiac event",
            "Severe fracture - fall injury",
            "Acute respiratory distress",
            "Severe allergic reaction",
            "Post-operative complication"
        ]
        
        doctors = self.store.get_all_doctors()
        
        # Add 1-2 emergencies to random doctors
        num_emergencies = random.randint(1, 2)
        
        for _ in range(num_emergencies):
            doctor = random.choice(doctors)
            slots = self.store.get_doctor_slots(doctor.id, self.simulation_date)
            
            if slots:
                # Emergency goes to a slot that's reasonably full
                full_slots = [s for s in slots 
                             if self.store.get_slot_statistics(s.id)["active"] >= s.max_capacity * 0.7]
                
                if full_slots:
                    slot = random.choice(full_slots)
                else:
                    slot = random.choice(slots)
                
                name, phone = self._get_next_patient()
                note = random.choice(emergency_notes)
                
                emergency_token, position, bumped = self.allocator.insert_emergency(
                    patient_name=name,
                    patient_phone=phone,
                    slot_id=slot.id,
                    notes=note
                )
                emergencies += 1
                
                msg = f"EMERGENCY: {name} - {note} -> {doctor.name} (position {position})"
                if bumped:
                    msg += f". Bumped: {bumped.patient_name}"
                
                self._log_event(
                    "EMERGENCY",
                    msg,
                    emergency_token.id,
                    slot.id
                )
        
        self._log_event("PHASE", f"Emergencies phase complete: {emergencies} emergencies")
        return emergencies
    
    def simulate_afternoon_session(self):
        """
        Simulate afternoon OPD activity.
        
        Afternoon typically has:
        - More walk-ins
        - Fewer online bookings
        - Occasional emergencies
        """
        self._log_event("PHASE", "=== AFTERNOON SESSION ===")
        
        tokens_added = 0
        doctors = self.store.get_all_doctors()
        
        for doctor in doctors:
            slots = self.store.get_doctor_slots(doctor.id, self.simulation_date)
            afternoon_slots = [s for s in slots if s.start_time.hour >= 14]
            
            for slot in afternoon_slots:
                stats = self.store.get_slot_statistics(slot.id)
                
                # Fill remaining capacity with walk-ins
                while stats["available"] > 0:
                    name, phone = self._get_next_patient()
                    source = random.choices(
                        [TokenSource.WALK_IN, TokenSource.FOLLOW_UP, TokenSource.PAID_PRIORITY],
                        weights=[0.6, 0.3, 0.1]
                    )[0]
                    
                    try:
                        token, pos = self.allocator.allocate_token(
                            patient_name=name,
                            patient_phone=phone,
                            slot_id=slot.id,
                            source=source
                        )
                        tokens_added += 1
                        self._log_event(
                            source.value.upper(),
                            f"{name} - {source.value} for {doctor.name}",
                            token.id,
                            slot.id
                        )
                        stats = self.store.get_slot_statistics(slot.id)
                    except AllocationError:
                        break
        
        self._log_event("PHASE", f"Afternoon session complete: {tokens_added} new tokens")
        return tokens_added
    
    def simulate_consultations(self):
        """
        Simulate some consultations completing.
        
        This shows the token lifecycle from WAITING -> CALLED -> COMPLETED.
        """
        self._log_event("PHASE", "=== CONSULTATIONS ===")
        
        completed = 0
        doctors = self.store.get_all_doctors()
        
        for doctor in doctors:
            slots = self.store.get_doctor_slots(doctor.id, self.simulation_date)
            
            for slot in slots:
                # Complete 30-60% of waiting tokens
                num_to_complete = random.randint(3, 6)
                
                for _ in range(num_to_complete):
                    token = self.allocator.call_next_token(slot.id)
                    if token:
                        self.allocator.complete_token(token.id)
                        completed += 1
        
        self._log_event("PHASE", f"Consultations complete: {completed} patients seen")
        return completed
    
    def run_full_simulation(self) -> SimulationResult:
        """
        Run a complete OPD day simulation.
        
        Phases:
        1. Setup doctors and slots
        2. Online bookings (advance)
        3. Morning rush (walk-ins, follow-ups)
        4. Cancellations and no-shows
        5. Delays
        6. Emergencies
        7. Afternoon session
        8. Consultations
        9. Generate summary
        """
        # Reset for fresh simulation
        self.events.clear()
        self._log_event("SIMULATION", "=== STARTING FULL OPD SIMULATION ===")
        
        # Run all phases
        self.setup_doctors_and_slots()
        online_count = self.simulate_online_bookings()
        morning_tokens = self.simulate_morning_rush()
        cancelled, no_shows = self.simulate_cancellations_and_no_shows()
        delays = self.simulate_delays()
        emergencies = self.simulate_emergencies()
        afternoon_count = self.simulate_afternoon_session()
        completed = self.simulate_consultations()
        
        # Generate summaries
        doctors = self.store.get_all_doctors()
        doctor_summaries = []
        
        for doctor in doctors:
            try:
                summary = self.allocator.get_doctor_summary(doctor.id, self.simulation_date)
                doctor_summaries.append(summary)
            except AllocationError:
                pass
        
        # Calculate aggregate statistics
        total_tokens = sum(s.total_tokens_allocated for s in doctor_summaries)
        total_emergencies = sum(s.emergency_count for s in doctor_summaries)
        avg_utilization = sum(s.average_utilization for s in doctor_summaries) / len(doctor_summaries)
        
        self._log_event("SIMULATION", "=== SIMULATION COMPLETE ===")
        
        return SimulationResult(
            events=self.events,
            reassignments=self.allocator.get_reallocation_log(),
            doctor_summaries=doctor_summaries,
            total_tokens_allocated=total_tokens,
            total_emergencies=total_emergencies,
            total_cancellations=cancelled,
            total_no_shows=no_shows,
            total_delays=delays,
            average_utilization=round(avg_utilization, 2)
        )


# Result of the most recent run, so the events endpoint can return it
_last_result: Optional[SimulationResult] = None


def run_simulation() -> SimulationResult:
    """
    Convenience function to run a full simulation.
    
    Returns SimulationResult with all metrics and logs.
    """
    global _last_result
    simulator = OPDSimulator()
    _last_result = simulator.run_full_simulation()
    return _last_result


def get_last_simulation() -> Optional[SimulationResult]:
    """The result of the most recent simulation run, or None if none has run."""
    return _last_result
