# Shape Recognition Dashboard

A web-based dashboard for the Shape Recognition & Auto-Learning System.

## Features

- **Dashboard**: Overview statistics, charts, and recent activity
- **Shapes Registry**: Browse all registered shapes with filtering
- **Templates**: View templates and their styles
- **PPTX Extraction**: Upload and extract shapes from PowerPoint files
- **Learning History**: Track all template learning sessions

## Quick Start

### 1. Install Dependencies

```bash
cd scripts
pip install -r requirements.txt
```

### 2. Initialize Database (first time only)

```bash
python init_db.py
```

### 3. Start the Dashboard

```bash
python start_dashboard.py
```

Or manually with uvicorn:

```bash
uvicorn api:app --reload --port 8000
```

### 4. Open in Browser

Navigate to: http://localhost:8000

## API Endpoints

### Statistics
- `GET /api/stats` - Overall statistics
- `GET /api/stats/timeline` - Extraction timeline data
- `GET /api/stats/categories` - Category breakdown

### Shapes
- `GET /api/shapes` - List shapes (with filtering)
- `GET /api/shapes/{id}` - Get shape details

### Templates
- `GET /api/templates` - List all templates
- `GET /api/templates/{name}` - Get template details

### Extraction
- `POST /api/extract` - Upload and extract PPTX
- `GET /api/extractions` - List recent extractions

### History
- `GET /api/history` - Learning history

### Health
- `GET /api/health` - Health check

## File Structure

```
scripts/
├── api.py                  # FastAPI backend
├── init_db.py              # Database initialization
├── db_interface.py         # Database interface
├── enhanced_extraction.py  # PPTX extraction with learning
├── learn_template.py       # CLI for template learning
├── start_dashboard.py      # Dashboard startup script
├── requirements.txt        # Python dependencies
└── dashboard/
    ├── index.html          # Dashboard HTML
    ├── styles.css          # Dashboard styles
    └── app.js              # Dashboard JavaScript
```

## Development

The dashboard uses:
- **Backend**: FastAPI (Python)
- **Frontend**: Vanilla HTML/CSS/JavaScript
- **Charts**: Chart.js
- **Database**: SQLite

### Running in Development

```bash
uvicorn api:app --reload --port 8000
```

The `--reload` flag enables hot reloading for development.

## Screenshots

### Dashboard
Shows key statistics, shape distribution charts, and recent learning sessions.

### Shapes Registry
Browse and filter all registered shapes by type and category.

### PPTX Extraction
Drag & drop PPTX files to extract shapes and learn templates.

## Troubleshooting

### Database not found
Run `python init_db.py` to create the database.

### Port already in use
Use a different port: `python start_dashboard.py --port 8001`

### CORS errors
The API allows all origins by default. Check your browser console for details.
