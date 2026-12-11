# Yanchi AI (ያንቺ AI)

Workers' rights voice and legal guidance assistant for Ethiopian factory workers, grounded in **Ethiopian Labour Proclamation No. 1156/2019** and **International Labour Organization (ILO) Conventions**.

---

## Collaborator Quick Start (Windows)

### 1. Clone the Repository
```bash
git clone https://github.com/Diborahabite/yaanchi-ai.git
cd yaanchi-ai
```

### 2. Set Up Python Virtual Environment & Install Dependencies
```cmd
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
cd ..
```
*(macOS / Linux: `cd backend && python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt`)*

### 3. Configure Environment Variables (`backend/.env`)
Copy the example environment file and add your API key:
```cmd
copy backend\.env.example backend\.env
```
Open `backend\.env` and fill in your credentials:
```env
CFA_BASE_URL=https://gateway.sandbox.codeforafrica.org
CFA_API_KEY=your_cfa_api_key_here
CFA_VECTOR_STORE_ID=AFZQIRV5FQ
CFA_MODEL_NAME=bedrock-google-gemma-3-27b-it
APP_API_KEY=your_app_api_key_here
```
*(Optional: add `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `S3_BUCKET_NAME` if testing Amazon Transcribe directly. Never commit `.env` files to Git.)*

### 4. Run the Backend Server & Web App
Start the FastAPI backend using the launcher script:
```cmd
backend\run_backend.bat
```
*(Or from the repository root: `run_backend.bat`)*

Once running, open:
- **Mobile Web App**: http://localhost:8000/app
- **Stealth Calculator Disguise**: http://localhost:8000/calculator
- **Swagger API Docs**: http://localhost:8000/docs
- **Health Check**: http://localhost:8000/health

### 5. Run Tests
```cmd
backend\venv\Scripts\pytest backend\tests -v
```

---

## Mobile App (Expo / React Native — Optional)
```cmd
cd mobile
npm install
npx expo start
```
