# AIOps Application

A backend API that ingests IT incident alerts, orchestrates AI-driven analysis, and pushes actionable insights to Ops teams via Microsoft Teams. The system integrates ServiceNow, AIStudio, and Cosmos DB, with use of background processing and strict audit logging per incident.

## Project Structure

```
.
├── main.py                 # Main application entry point
├── requirements.txt        # Python dependencies
├── .env                    # Environment variables (not committed)
├── app/
│   ├── __init__.py         # Package init file
│   ├── api/
│   │   ├── __init__.py     # API package init file
│   │   └── v1/
│   │       ├── __init__.py # V1 API package init file
│   │       └── router.py   # API routes
│   ├── models/
│   │   ├── __init__.py     # Models package init file
│   │   └── alert.py        # Data model
│   ├── services/
│   │   ├── __init__.py     # Services package init file
│   │   └── alert_service.py # Business logic
│   ├── background/
│   │   ├── __init__.py     # Background processing init file
│   │   └── ai_processing.py # Async background tasks
│   ├── db/
│   │   ├── __init__.py     # Database package init file
│   │   ├── cosmos_client.py # Cosmos DB client
│   │   └── incident_repository.py # Incident persistence
│   ├── integrations/
│   │   ├── __init__.py     # Integrations package init file
│   │   ├── ai_studio_client.py # AI Studio client
│   │   └── teams_client.py # Teams client
│   └── core/
│       ├── __init__.py     # Core package init file
│       └── config.py       # Application configuration
└── .clinerules/
    └── instructions.md     # Project guidelines
```

## Technology Stack

- **Language**: Python (PEP 8 compliant)
- **API Framework**: FastAPI
- **Database**: Azure Cosmos DB (SQL API) using `azure-cosmos`
- **Async & Background Tasks**: FastAPI background tasks / asyncio
- **External Integrations**:
  - ServiceNow (incoming alerts only)
  - Microsoft Teams (outgoing notifications)
  - AI Studio (external AI system accessed via HTTP API)

## Installation

### Prerequisites

- Python 3.8+
- pip
- Azure Cosmos DB account
- Azure Managed Identity configured (for production)

### Setup Steps

1. **Clone the repository**
   ```bash
   git clone <repository-url>
   cd aiops-src
   ```

2. **Create virtual environment**
   ```bash
   python -m venv venv
   venv\Scripts\activate.bat
   ```

3. **Install dependencies**
   ```bash
   python -m pip install -r requirements.txt
   ```

4. **Configure environment variables**
   
   Create a `.env` file in the root directory with the following variables:
   ```env
   COSMOS_DB_ENDPOINT=https://your-cosmos-account.documents.azure.com:443/
   AI_STUDIO_BASE_URL=https://your-ai-studio-api.com
   TEAMS_BASE_URL=https://your-teams-api.com
   ENABLE_LOGGING=TRUE
   ```

5. **Run the application**
   ```bash
   python main.py
   ```

## API Endpoints

### Health Checks
- `GET /health` - Application liveness check
- `GET /health-database` - Cosmos DB connectivity check

### Main Endpoint
- `POST /v1/alert` - Receive inbound alerts from ServiceNow

## Architecture

### High-Level Flow
1. ServiceNow raises an incident and calls `POST /alert`
2. Raw payload is persisted immediately in Cosmos DB using `incident_id` as the partition / tracking key
3. API responds synchronously with HTTP 200
4. All AI processing runs asynchronously in a background workflow
5. Every request/response exchanged with **AI Studio (external system)** is logged and traceable via `incident_id`

### Key Features
- **Stateless Bridge**: Acts as a bridge between ServiceNow and AI Studio
- **Asynchronous Processing**: All AI-related processing runs in background tasks
- **Audit Logging**: Complete audit trail per incident with append-only persistence
- **Idempotent Background Tasks**: Background tasks are idempotent per `incident_id`
- **External Integration**: Secure integration with ServiceNow, AI Studio, and Microsoft Teams

## Development Guidelines

### File Organization
- `app/api/` - FastAPI routers (versioned under `/v1`)
- `app/models/` - Pydantic request/response models
- `app/services/` - Orchestration and coordination logic
- `app/background/` - Async/background workflows
- `app/db/` - Cosmos DB access and repositories
- `app/integrations/` - External system clients (ServiceNow inbound, AI Studio outbound, Teams)

### Coding Standards
- Follow PEP 8 strictly
- Use type hints for all function signatures
- Prefer explicit, readable code over abstraction
- Keep functions focused and small
- Use dependency injection for shared concerns
- Centralize configuration using environment-based settings
