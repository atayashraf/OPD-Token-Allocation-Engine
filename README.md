# OPD Token Allocation Engine

A production-ready backend service for hospital OPD (Out-Patient Department) token management with **elastic capacity management**.

## Features

- **Priority-based Token Allocation**: Emergency > Paid > Follow-up > Online > Walk-in
- **Dynamic Capacity Management**: Hard limits with emergency override
- **Waitlist**: Full slots can waitlist patients; cancellations and no-shows promote the next one automatically
- **Automatic Reallocation**: Handles cancellations, no-shows, delays, with a queryable history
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
└── tests/                      # pytest suite (engine + HTTP API)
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
| POST | `/api/v1/slots/{id}/emergency` | Insert emergency token (JSON body) |

### Tokens

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/tokens` | Allocate new token |
| GET | `/api/v1/tokens/{id}` | Get token details |
| POST | `/api/v1/tokens/{id}/cancel` | Cancel token |
| POST | `/api/v1/tokens/{id}/no-show` | Mark as no-show |
| POST | `/api/v1/tokens/{id}/complete` | Mark as completed |

`POST /api/v1/tokens` accepts `"waitlist_if_full": true`. When the slot is full the
token is created with status `waitlisted` (instead of a 409) and moves into the queue
automatically when a cancellation or no-show frees a seat. Cancel and no-show
responses list any promoted tokens in `promoted_from_waitlist`.

### Reallocations

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/reallocations?slot_id=&doctor_id=` | History of emergency bumps, delay moves and waitlist promotions |

### Simulation

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/simulation/run` | Run full OPD simulation |
| POST | `/api/v1/simulation/run-summary` | Run and get formatted summary |
| GET | `/api/v1/simulation/events` | Event log of the last run |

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
curl -X POST http://localhost:8000/api/v1/slots/SLOT001/emergency \
  -H "Content-Type: application/json" \
  -d '{"patient_name": "Jane Doe", "patient_phone": "9876543211", "notes": "Chest pain"}'
```

### Run Simulation

```bash
curl -X POST http://localhost:8000/api/v1/simulation/run-summary
```

## Algorithm Details

### Token Allocation

1. Validate slot exists and has capacity (emergency bypasses this).
   Capacity counts waiting, called **and completed** tokens: a finished
   consultation does not reopen a seat. Cancelled and no-show tokens do.
   The check and the create run under one lock, so concurrent requests
   cannot both take the last seat.
2. If full: reject with 409, or waitlist when `waitlist_if_full` is set
3. Assign priority based on token source
4. Generate unique token number with source prefix (E=Emergency, P=Paid, etc.)
5. Calculate queue position based on priority and sequence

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

### 3. Waitlist Is Per Slot
**Decision**: A freed seat is filled only from the same slot's waitlist (priority, then FIFO), not from other slots' overflow  
**Trade-off**: A seat can stay empty while another slot has a waitlist  
**Rationale**: Patients chose a time; moving them across slots without consent causes confusion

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
| Cancellation after allocation | Token marked cancelled, seat freed and offered to the slot's waitlist |
| Slot full for a non-emergency | 409, or waitlisted when `waitlist_if_full` is set |
| Concurrent bookings for the last seat | Capacity check and create are atomic; only one succeeds |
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
pip install -r requirements-dev.txt
python -m pytest
```

Manual checks against a running server:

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
