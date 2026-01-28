# OPD Token Allocation Engine

A production-ready backend service for hospital OPD (Out-Patient Department) token management with **elastic capacity management**.

## Features

- **Priority-based Token Allocation**: Emergency > Paid > Follow-up > Online > Walk-in
- **Dynamic Capacity Management**: Hard limits with emergency override
- **Automatic Reallocation**: Handles cancellations, no-shows, delays
- **Emergency Insertion**: Highest priority with optional bumping
- **FIFO Fairness**: First-come-first-served within same priority
- **Comprehensive Reporting**: Slot status and doctor summaries

## Architecture

```
opd-token-allocation-engine/
├── main.py                     # FastAPI application entry point
├── requirements.txt            # Python dependencies
├── README.md                   # This file
└── src/
    ├── models/
    │   ├── enums.py            # Token sources, statuses, priorities
    │   └── schemas.py          # Pydantic models for all entities
    ├── services/
    │   ├── data_store.py       # In-memory storage (DB-ready design)
    │   ├── token_allocator.py  # Core allocation algorithm
    │   └── simulation.py       # OPD day simulation
    └── api/
        ├── routes.py           # REST API endpoints
        └── simulation_routes.py # Simulation endpoints
```

## Quick Start

### 1. Setup Environment

```bash
# Create virtual environment
python -m venv venv

# Activate (Windows)
.\venv\Scripts\activate

# Activate (Unix/Mac)
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 2. Run the Server

```bash
# Development mode with auto-reload
uvicorn main:app --reload

# Or run directly
python main.py
```

### 3. Access the API

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc
- **Health Check**: http://localhost:8000/health

## API Endpoints

### Doctors

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/doctors` | Create a new doctor |
| GET | `/api/v1/doctors` | List all doctors |
| GET | `/api/v1/doctors/{id}` | Get doctor by ID |
| GET | `/api/v1/doctors/{id}/summary?date=YYYY-MM-DD` | Get OPD summary |
| GET | `/api/v1/doctors/{id}/slots` | List doctor's slots |

### Slots

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/slots` | Create a time slot |
| GET | `/api/v1/slots/{id}` | Get slot status |
| POST | `/api/v1/slots/{id}/delay` | Mark slot as delayed |
| POST | `/api/v1/slots/{id}/call-next` | Call next token |
| POST | `/api/v1/slots/{id}/emergency` | Insert emergency token |

### Tokens

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/tokens` | Allocate new token |
| GET | `/api/v1/tokens/{id}` | Get token details |
| POST | `/api/v1/tokens/{id}/cancel` | Cancel token |
| POST | `/api/v1/tokens/{id}/no-show` | Mark as no-show |
| POST | `/api/v1/tokens/{id}/complete` | Mark as completed |

### Simulation

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/simulation/run` | Run full OPD simulation |
| POST | `/api/v1/simulation/run-summary` | Run and get formatted summary |

## Priority System

| Priority | Source | Value | Description |
|----------|--------|-------|-------------|
| 1 (Highest) | Emergency | `emergency` | Life-threatening cases |
| 2 | Paid Priority | `paid` | Premium service patients |
| 3 | Follow-up | `follow_up` | Returning patients |
| 4 | Online | `online` | Pre-booked appointments |
| 5 (Lowest) | Walk-in | `walk_in` | OPD desk walk-ins |

## Usage Examples

### Create a Doctor

```bash
curl -X POST http://localhost:8000/api/v1/doctors \
  -H "Content-Type: application/json" \
  -d '{"name": "Dr. Smith", "department": "General Medicine"}'
```

### Create a Time Slot

```bash
curl -X POST http://localhost:8000/api/v1/slots \
  -H "Content-Type: application/json" \
  -d '{
    "doctor_id": "DOC001",
    "start_time": "09:00",
    "end_time": "10:00",
    "max_capacity": 10,
    "date": "2026-01-28"
  }'
```

### Allocate a Token

```bash
curl -X POST http://localhost:8000/api/v1/tokens \
  -H "Content-Type: application/json" \
  -d '{
    "patient_name": "John Doe",
    "patient_phone": "9876543210",
    "slot_id": "SLOT001",
    "source": "online"
  }'
```

### Insert Emergency

```bash
curl -X POST "http://localhost:8000/api/v1/slots/SLOT001/emergency?patient_name=Jane%20Doe&patient_phone=9876543211&notes=Chest%20pain"
```

### Run Simulation

```bash
curl -X POST http://localhost:8000/api/v1/simulation/run-summary
```

## Algorithm Details

### Token Allocation

1. Validate slot exists and has capacity (emergency bypasses this)
2. Assign priority based on token source
3. Generate unique token number with source prefix (E=Emergency, P=Paid, etc.)
4. Calculate queue position based on priority and sequence

### Emergency Handling

1. Emergency tokens always succeed (bypass capacity limits)
2. If slot is over capacity, attempt to bump lowest-priority waiting token
3. Bumped token is moved to next available slot for same doctor
4. If no slot available, emergency still takes precedence in queue

### Delay Handling

1. Mark slot as delayed with duration
2. For significant delays (≥30 min), optionally auto-reallocate
3. Lowest-priority tokens may be moved to next slot
4. Affected patients should be notified (out of scope for this demo)

### Fairness Guarantees

- **FIFO within priority**: Sequence numbers maintain arrival order
- **Priority never changes**: Walk-in can't become paid mid-queue
- **Transparent queue**: Patients can see their position

## Trade-offs & Design Decisions

### 1. Emergency Override
**Decision**: Emergencies exceed capacity limits  
**Trade-off**: May cause delays for scheduled patients  
**Rationale**: Medical emergencies take absolute precedence

### 2. Bumping Strategy
**Decision**: Bump lowest-priority, latest arrival  
**Trade-off**: Walk-ins may experience frequent bumping  
**Rationale**: Higher priority patients planned/paid ahead

### 3. No Automatic Waitlist Filling
**Decision**: Cancelled slots don't auto-fill from other slots  
**Trade-off**: Possible underutilization  
**Rationale**: Simpler, more predictable system

### 4. In-Memory Storage
**Decision**: Dictionary-based storage  
**Trade-off**: Data loss on restart  
**Rationale**: Easy to swap with real DB (designed for it)

### 5. FIFO Within Priority
**Decision**: Sequence numbers maintain arrival order within same priority  
**Trade-off**: Earlier arrivals may wait longer if higher-priority patients arrive later  
**Rationale**: Fairness within priority class; rewards early arrival

### 6. Explicit No-Show Marking
**Decision**: No-shows require explicit API call (not time-based auto-detection)  
**Trade-off**: Requires staff action  
**Rationale**: Avoids false positives from delayed patients; keeps system deterministic

## Edge Cases Handled

| Edge Case | How It's Handled |
|-----------|------------------|
| Emergency when slot is full | Bypasses capacity, bumps lowest-priority waiting token |
| Multiple emergencies in same slot | All allocated; capacity can exceed limit temporarily |
| Cancellation after allocation | Token marked cancelled, slot capacity freed |
| Doctor delay (≥30 min) | Auto-reallocates lowest-priority tokens to next slot |
| No available slot for bumped token | Token stays in queue but emergency takes precedence |
| Duplicate patient requests | Allowed (real-world: same patient, different visits) |
| Empty queue when calling next | Returns 204 No Content gracefully |
| Invalid token status transition | Returns 400 Bad Request with error code |

## Sample Simulation Output

```
============================================================
OPD DAY SIMULATION SUMMARY
============================================================

📊 OVERALL STATISTICS
   Total Tokens Allocated: 67
   Total Emergencies: 2
   Total Cancellations: 8
   Total No-Shows: 3
   Total Delays: 1
   Average Utilization: 78.5%

👨‍⚕️ DOCTOR SUMMARIES

   Dr. Anil Sharma (General Medicine)
   ├── Slots: 4
   ├── Tokens: 28
   ├── Completed: 18
   ├── Cancelled: 4
   ├── No-Shows: 1
   ├── Emergencies: 1
   └── Utilization: 82.3%

   Dr. Meena Patel (Cardiology)
   ├── Slots: 3
   ├── Tokens: 19
   ├── Completed: 12
   ├── Cancelled: 2
   ├── No-Shows: 1
   ├── Emergencies: 1
   └── Utilization: 76.2%

   Dr. Rajiv Kumar (Orthopedics)
   ├── Slots: 3
   ├── Tokens: 20
   ├── Completed: 14
   ├── Cancelled: 2
   ├── No-Shows: 1
   ├── Emergencies: 0
   └── Utilization: 77.1%

🔄 TOKEN REASSIGNMENTS
   • W012: SLOT002 → SLOT003 (emergency_bump)
   • W018: SLOT005 → SLOT006 (delay_reallocation)

============================================================
```

## Extending for Production

### Database Integration

Replace `DataStore` methods with ORM queries:

```python
# Current (in-memory)
self._doctors[doctor_id] = doctor

# Production (SQLAlchemy)
session.add(doctor)
session.commit()
```

### Authentication

Add OAuth2/JWT middleware:

```python
from fastapi.security import OAuth2PasswordBearer
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")
```

### Notifications

Add webhook/SMS integration for:
- Token allocation
- Queue position updates
- Cancellations
- Delays

### Persistence

- PostgreSQL for ACID compliance
- Redis for caching slot status
- Event sourcing for audit trail

## Testing

```bash
# Run simulation endpoint
curl -X POST http://localhost:8000/api/v1/simulation/run-summary | python -m json.tool

# Check slot status
curl http://localhost:8000/api/v1/slots/SLOT001 | python -m json.tool

# Get doctor summary
curl "http://localhost:8000/api/v1/doctors/DOC001/summary?date=2026-01-28" | python -m json.tool
```

## License

MIT License - Free for educational and commercial use.
