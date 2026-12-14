# AI Media Agent

An AI-powered agent built with Google's Agentic Development Kit (ADK) and Gemini models that automatically transforms blog posts into professional infographics.

The application features a robust FastAPI backend combined with a spatial-canvas Vanilla JavaScript frontend.

## Interface

The studio pairs a one-field brief (blog URL) with a proof sheet. The process list on the left shows fetch → design → critique → regenerate; the generated poster lands in the proof sheet with a download action.

![Infographic studio with a generated poster](screenshots/result.png)

*Screenshot: UI preview; the poster is sample output. Generating an infographic needs the backend dependencies plus Google Cloud Vertex AI / Gemini credentials (see Setup below); then run `uvicorn main:app --reload` and open <http://localhost:8000>. On phones the canvas switches between Brief and Artboard instead of stacking both sheets.*

![Infographic studio: empty proof sheet](screenshots/homepage.png)

## 📂 Project Structure

```text
media_agent/
│
├── main.py                # FastAPI server entry point (serves API and Frontend)
├── requirements.txt       # Project dependencies
│
├── backend/
│   ├── agent.py           # Core ADK agent logic
│   └── static/            # Generated infographics are stored here
│
└── frontend/
    ├── index.html         # Frontend interface
    ├── style.css          # Spatial-canvas styling and responsive layout
    └── script.js          # API interactions
```

## 🚀 Setup & Installation

1. **Install Dependencies**
   Ensure you have Python installed, then install the required packages:
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure Credentials**
   The agent requires access to Google Cloud Vertex AI / Gemini. 
   - Fetch your Service Account Key `.json` file from your Google Cloud Console.
   - Place the `.json` file in a secure location on your machine (e.g. your project root).
   - Update your environment variables or the authentication logic to reference this `.json` file.

3. **Start the Server**
   The application uses a single FastAPI server to handle both the API endpoints and serve the frontend UI.
   ```bash
   uvicorn main:app --reload
   ```

4. **Access the Application**
   Open your browser and navigate to:
   [http://localhost:8000](http://localhost:8000)

## 💡 How it works
- Enter a blog URL in the web interface.
- The `backend/agent.py` fetches the text content, formulates a prompt, and generates an infographic using Gemini.
- The generated image is saved locally and served back to the UI for viewing and downloading.
