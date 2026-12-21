"""
OPD Token Allocation Engine - Main Application Entry Point.

This FastAPI application provides a complete token management system
for hospital OPD (Out-Patient Department) operations.

Features:
- Doctor and slot management
- Priority-based token allocation
- Dynamic reallocation on cancellations/delays
- Emergency token insertion
- Comprehensive reporting

Run with: uvicorn main:app --reload
API docs available at: http://localhost:8000/docs
"""

import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import router as main_router
from src.api.simulation_routes import router as simulation_router

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)

# =============================================================================
# APPLICATION SETUP
# =============================================================================

app = FastAPI(
    title="OPD Token Allocation Engine",
    description="""
## Hospital OPD Token Management System

A production-ready token allocation system with **elastic capacity management**.

### Features

- **Priority-based allocation**: Emergency > Paid > Follow-up > Online > Walk-in
- **Dynamic reallocation**: Handles cancellations, no-shows, delays, emergencies
- **Capacity management**: Hard limits with emergency override
- **FIFO within priority**: Fairness guaranteed within same priority class

### Token Sources

| Source | Priority | Description |
|--------|----------|-------------|
| Emergency | 1 (Highest) | Urgent medical cases |
| Paid Priority | 2 | Paid expedited service |
| Follow-up | 3 | Returning patients |
| Online | 4 | Pre-booked online |
| Walk-in | 5 (Lowest) | OPD desk walk-ins |

### Key Behaviors

1. **Emergency tokens** bypass capacity limits
2. **Cancellations** free up seats; the slot's waitlist is promoted automatically
3. **Delays** may trigger automatic reallocation
4. **Bumping** moves lowest-priority tokens when needed
    """,
    version="1.0.0",
    contact={
        "name": "OPD System Support",
        "email": "support@hospital.com"
    },
    license_info={
        "name": "MIT",
    }
)

# CORS middleware for cross-origin requests
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify allowed origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =============================================================================
# ROUTES
# =============================================================================

# Main API routes
app.include_router(main_router, prefix="/api/v1", tags=["OPD Operations"])

# Simulation routes
app.include_router(simulation_router, prefix="/api/v1")


# =============================================================================
# ROOT ENDPOINTS
# =============================================================================

@app.get("/", tags=["Health"])
async def root():
    """
    Root endpoint - API health check.
    
    Returns basic API information and status.
    """
    return {
        "service": "OPD Token Allocation Engine",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs",
        "redoc": "/redoc"
    }


@app.get("/health", tags=["Health"])
async def health_check():
    """
    Health check endpoint for monitoring.
    
    Returns detailed health status for load balancers and monitoring systems.
    """
    return {
        "status": "healthy",
        "service": "opd-token-allocation-engine",
        "checks": {
            "api": "ok",
            "data_store": "ok"
        }
    }


# =============================================================================
# STARTUP/SHUTDOWN EVENTS
# =============================================================================

@app.on_event("startup")
async def startup_event():
    """Application startup handler."""
    logger.info("OPD Token Allocation Engine starting up...")
    logger.info("API documentation available at /docs")


@app.on_event("shutdown")
async def shutdown_event():
    """Application shutdown handler."""
    logger.info("OPD Token Allocation Engine shutting down...")


# =============================================================================
# MAIN ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )
