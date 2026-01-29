# Copilot Instructions

## Project Overview

AIOps Application is a backend API that ingests IT incident alerts, orchestrates AI-driven analysis, and pushes actionable insights to Ops teams via Microsoft Teams. The system integrates ServiceNow, Azure AI services, and Cosmos DB, with heavy use of background processing and strict audit logging per incident.

## Technology Stack

* Language: Python (PEP 8 compliant)
* API Framework: FastAPI
* Database: Azure Cosmos DB (SQL API) using `azure-cosmos`
* Async & Background Tasks: FastAPI background tasks / asyncio
* External Integrations:

  * ServiceNow (incoming alerts only)
  * Microsoft Teams (outgoing notifications)
  * AI Studio (external AI system accessed via HTTP API)

## Architecture & Flow

### High-Level Flow

* ServiceNow raises an incident and calls `POST /alert`
* Raw payload is persisted immediately in Cosmos DB using `incident_id` as the partition / tracking key
* API responds synchronously with HTTP 200
* All AI processing runs asynchronously in a background workflow
* Every request/response exchanged with **AI Studio (external system)** is logged and traceable via `incident_id`

### Background Processing Responsibilities

* Normalize and clean ServiceNow payloads before forwarding
* Act as a **stateless bridge** between ServiceNow and AI Studio
* Forward requests to AI Studio via external HTTP API
* Receive AI Studio responses and transform them for Teams delivery
* Do not create, manage, or version AI prompts locally

## API Design Guidelines

### API Versioning & Base Paths

* All public APIs must be versioned
* Current version: `v1`
* Do not introduce unversioned endpoints
* Future breaking changes require a new version (e.g., `v2`)

### Endpoints

* **POST `/v1/alert`**

  * Receives inbound alerts from ServiceNow
  * Validates headers and request schema
  * Persists raw payload and enqueues background processing

* **GET `/v1/health`**

  * Application liveness check

* **GET `/v1/health-database`**

  * Cosmos DB connectivity check

Rules:

* Version prefix must be part of the route definition
* Do not alias or duplicate endpoints across versions
* Routers must be mounted under `/v1`

### Health Check APIs

#### `GET /health`

* Purpose: **Application liveness check**
* Must:

  * Return HTTP 200 when the service is running
  * Perform no external network calls
  * Execute in constant time
* Response must be lightweight and deterministic

Example response:

```json
{
  "status": "ok",
  "service": "aiops-application"
}
```

#### `GET /health-database`

* Purpose: **Cosmos DB connectivity check**
* Must:

  * Perform a minimal read or metadata call against Cosmos DB
  * Validate client initialization and credentials
  * Fail fast on timeout or authentication errors
* Must NOT:

  * Scan containers
  * Perform writes
  * Depend on background workflows

Example response:

```json
{
  "status": "ok",
  "database": "cosmosdb"
}
```

### Request Handling

* Perform schema validation using Pydantic models
* Reject requests early if required headers or fields are missing
* Do not embed business logic inside route handlers

## Data & Persistence (Cosmos DB)

### Incident Collection – Simplified Schema

> Purpose: Single source of truth for an incident lifecycle, API interactions, and AI analysis.
> Design: **Append-only, audit-friendly, incident-centric**. Payload values are intentionally truncated or summarized.

```json
{
  "id": "<uuid>",
  "incidentNumber": "<INC123456>",
  "correlationId": "<correlation-id>",
  "source": "ServiceNow",

  "serviceNow": {
    "sysId": "<sn-sys-id>",
    "priority": "P1 | P2 | P3",
    "category": "<category>",
    "assignmentGroup": "<group>",
    "apiTransactions": [
      {
        "transactionId": "<tx-id>",
        "endpoint": "<api-path>",
        "method": "POST",
        "responseStatus": 201,
        "durationMs": 0,
        "timestamp": "<iso-8601>"
      }
    ]
  },

  "teams": {
    "channelId": "<teams-channel-id>",
    "messageId": "<teams-message-id>",
    "apiTransactions": [
      {
        "transactionId": "<tx-id>",
        "endpoint": "<api-path>",
        "method": "POST",
        "responseStatus": 201,
        "durationMs": 0,
        "timestamp": "<iso-8601>"
      }
    ],
    "conversationHistory": [
      {
        "role": "user | bot",
        "content": "<short text>",
        "timestamp": "<iso-8601>"
      }
    ]
  },

  "aiStudio": {
    "projectId": "<project-id>",
    "agentId": "<agent-id>",
    "apiTransactions": [
      {
        "transactionId": "<tx-id>",
        "endpoint": "/invoke",
        "method": "POST",
        "responseStatus": 200,
        "durationMs": 0,
        "timestamp": "<iso-8601>"
      }
    ]
  },

  "status": "NEW | IN_PROGRESS | RESOLVED | FAILED",
  "createdAt": "<iso-8601>",
  "updatedAt": "<iso-8601>"
}
```

### Persistence Rules

* Use `incidentNumber` as the **logical partition / lookup key**
* Never overwrite or delete historical API transactions
* Store **summaries or references only**, not full external payloads
* Each external interaction appends a new transaction entry
* Timestamps must always be ISO 8601 (UTC)

## Asynchronous & Background Tasks

* Use background tasks or async workers for all AI-related processing
* Do not perform external HTTP calls inside synchronous request paths
* Ensure background tasks:

  * Are idempotent per `incident_id`
  * Log failures with sufficient context for replay
* Avoid global state in async workflows

## Integration Patterns

### ServiceNow (Inbound Only)

* ServiceNow is treated strictly as an **inbound alert source**
* The `/alert` endpoint is a **plain HTTP API endpoint**, not a bidirectional integration
* The application does NOT:

  * Call ServiceNow APIs
  * Perform outbound updates, comments, or state changes in ServiceNow
  * Maintain ServiceNow credentials or tokens

Rules:

* Treat all ServiceNow payloads as untrusted input
* Do not assume availability of ServiceNow after the initial POST
* Do not model ServiceNow as a dependency or external client
* Future outbound integration (if any) must be explicitly designed and approved

### AI Studio (External System)

* AI Studio is an **external, non-Azure system** accessed via HTTP APIs
* Treat AI Studio as an untrusted external dependency
* All calls to AI Studio must:

  * Be executed asynchronously
  * Be logged before and after execution
  * Include correlation via `incident_id`
* Do not assume availability, latency, or retries are handled externally
* Handle timeouts, partial responses, and failures explicitly
* Do not embed AI Studio logic in API route handlers

### Microsoft Teams

* Teams payloads must be:

  * Minimal
  * Human-readable
  * Free of raw AI output or debugging data

## Error Handling

* Fail fast on invalid input
* Wrap external service failures in domain-specific exceptions
* Do not expose internal errors or stack traces to external callers
* Background task errors must be logged and persisted with `incident_id`

## Logging & Observability

* Use structured logging (JSON-style fields)
* Every log entry must include `incident_id` when available
* Log major state transitions in the background workflow
* Avoid logging sensitive payload fields

## Coding Standards

### General Python Rules

* Follow PEP 8 strictly
* Use type hints for all function signatures
* Prefer explicit, readable code over abstraction
* Keep functions focused and small

### FastAPI-Specific

* Use dependency injection for shared concerns (auth, clients, config)
* Do not instantiate SDK clients inside request handlers
* Centralize configuration using environment-based settings

## What to NEVER Do

* Do not block HTTP request threads with AI or search calls
* Do not skip persistence of AI inputs or outputs
* Do not access Cosmos DB directly from route handlers
* Do not hard-code secrets, keys, or endpoints
* Do not introduce synchronous HTTP clients

## Preferred Patterns

* Thin API routes → service layer → background workflow
* Explicit data models for every external interaction
* Append-only persistence for auditability
* Clear separation between raw data, processed data, and presentation data

## File Organization

* `app/api/` – FastAPI routers (versioned under `/v1`)
* `app/models/` – Pydantic request/response models
* `app/services/` – Orchestration and coordination logic
* `app/background/` – Async/background workflows
* `app/db/` – Cosmos DB access and repositories
* `app/integrations/` – External system clients (ServiceNow inbound, AI Studio outbound, Teams)

Rules:

* Do not add prompt templates or AI logic directories
* AI behavior and prompt management live entirely in AI Studio
* This application acts only as a **bridge and audit layer**

## Dependencies & Libraries

### Approved

* fastapi
* pydantic
* azure-cosmos
* httpx (async only)
* azure-identity (Managed Identity authentication)
* microsoft-teams (Teams bot framework, cards, activities)

### Azure & Microsoft Teams SDK Usage

* Use `ManagedIdentityCredential` from `azure.identity` for all Azure authentication
* Do not use client secrets or certificates in code
* Teams interactions must use the official Microsoft Teams SDK abstractions

Approved imports:

```python
from azure.identity import ManagedIdentityCredential
from microsoft_teams.api import TypingActivityInput
from microsoft_teams.apps import App
from microsoft_teams.cards import AdaptiveCard
```

* Use `TypingActivityInput` to signal long-running operations to users
* Use `AdaptiveCard` for all Teams responses; do not send raw text unless necessary
* Centralize Teams app initialization; do not instantiate `App` per request

### Environment Variables (Required)

* `BOT_ID`
* `TEAMS_APP_ID`
* `TEAMS_APP_TENANT_ID`
* `BOT_AZURE_APP_SERVICE_RESOURCE_ID`
* `BOT_DOMAIN`

Rules:

* All credentials and identifiers must come from environment variables
* Do not hard-code IDs, domains, or tenant values
* Validate presence of required environment variables at application startup

### Forbidden

* Synchronous HTTP clients (e.g., requests)
* ORMs or SQL abstractions not compatible with Cosmos DB
* Global mutable state for request or incident tracking
* Secret-based authentication when Managed Identity is available
