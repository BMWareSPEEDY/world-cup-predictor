from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional
import os
import sys
import json

# Add parent directory to path to import model
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from model.poisson_model import PoissonModel
from model.elo import EloCalculator
from model.dynamic_adjuster import DynamicAdjuster
from model.simulator import MatchSimulator
from data.download_data import download_and_clean_data, download_and_process_player_data

app = FastAPI(title="World Cup Predictor API")

# Mount static files
app.mount("/static", StaticFiles(directory="app/static"), name="static")

@app.middleware("http")
async def add_no_cache_header(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static/") or request.url.path == "/":
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

# Globals for models
poisson_model = None
elo_calculator = None
dynamic_adjuster = None
simulator = None

@app.on_event("startup")
async def startup_event():
    global poisson_model, elo_calculator, dynamic_adjuster, simulator
    
    print("\033[92m[STARTUP]\033[0m Initializing World Cup Predictor Server...")
    # Check if data exists
    data_path = "data/results.csv"
    squads_path = "data/squads.json"
    
    if not os.path.exists(data_path) or not os.path.exists(squads_path):
        print("\033[93m[STARTUP WARNING]\033[0m Required data files not found. Initiating auto-download...")
        df = download_and_clean_data()
        download_and_process_player_data()
    else:
        print(f"\033[92m[STARTUP]\033[0m Loading historical matches database from {data_path}...")
        import pandas as pd
        df = pd.read_csv(data_path)
    
    print("\033[92m[STARTUP]\033[0m Initializing ELO Rating System...")
    elo_calculator = EloCalculator()
    # Fit ELO and Poisson model
    print("\033[92m[STARTUP]\033[0m Training Poisson Goal Model on historical data...")
    poisson_model = PoissonModel()
    poisson_model.fit(df, elo_calculator)
    
    print("\033[92m[STARTUP]\033[0m Initializing live scrapers and dynamic adjusters...")
    dynamic_adjuster = DynamicAdjuster()
    simulator = MatchSimulator(poisson_model, elo_calculator, dynamic_adjuster)
    print("\033[92m[STARTUP]\033[0m All models ready. World Cup Predictor API is ONLINE!")

@app.get("/")
def read_root():
    return FileResponse("app/static/index.html")

class MatchRequest(BaseModel):
    team_a: str
    team_b: str
    team_a_overrides: Optional[dict] = None
    team_b_overrides: Optional[dict] = None
    venue_weather: Optional[dict] = None
    form_a: Optional[dict] = None
    form_b: Optional[dict] = None
    predicted_scores_popularity: Optional[list] = None
    h2h_data: Optional[dict] = None
    bookmaker_odds: Optional[dict] = None

@app.post("/api/predict")
def predict_match(req: MatchRequest):
    try:
        print(f"\033[96m[API POST /api/predict]\033[0m Simulating match: {req.team_a} vs {req.team_b}")

        if req.team_a_overrides:
            print(f"  Overrides {req.team_a}: {req.team_a_overrides}")
        if req.team_b_overrides:
            print(f"  Overrides {req.team_b}: {req.team_b_overrides}")
        result = simulator.simulate_match(
            req.team_a, req.team_b, 
            is_neutral=True, 
            team_a_overrides=req.team_a_overrides, 
            team_b_overrides=req.team_b_overrides,
            venue_weather=req.venue_weather,
            form_a=req.form_a,
            form_b=req.form_b,
            predicted_scores_popularity=req.predicted_scores_popularity,
            h2h_data=req.h2h_data,
            bookmaker_odds=req.bookmaker_odds
        )
        print(f"\033[96m[API POST /api/predict]\033[0m Simulation complete. Outcome: {result['team_a']} ({result['most_likely_score']}) {result['team_b']}")
        return result
    except Exception as e:
        print(f"\033[91m[API POST /api/predict ERROR]\033[0m {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/teams")
def get_teams():
    import json
    teams_file = "data/teams.json"
    print("\033[96m[API GET /api/teams]\033[0m Fetching all active tournament teams")
    if os.path.exists(teams_file):
        with open(teams_file, "r") as f:
            data = json.load(f)
            print(f"\033[96m[API GET /api/teams]\033[0m Returned {len(data)} teams")
            return data
    print(f"\033[93m[API GET /api/teams WARNING]\033[0m Teams file not found at {teams_file}")
    return []

@app.get("/api/squads")
def get_squads():
    import json
    squads_file = "data/squads.json"
    print("\033[96m[API GET /api/squads]\033[0m Fetching all squad rosters")
    if os.path.exists(squads_file):
        with open(squads_file, "r") as f:
            data = json.load(f)
            print(f"\033[96m[API GET /api/squads]\033[0m Returned squad lists for {len(data.keys())} teams")
            return data
    print(f"\033[93m[API GET /api/squads WARNING]\033[0m Squads file not found at {squads_file}")
    return {}

@app.get("/api/squad-ratings")
def get_squad_ratings():
    import json
    ratings_file = "data/squad_ratings.json"
    print("\033[96m[API GET /api/squad-ratings]\033[0m Fetching team overall/positional ratings")
    if os.path.exists(ratings_file):
        with open(ratings_file, "r") as f:
            data = json.load(f)
            print(f"\033[96m[API GET /api/squad-ratings]\033[0m Returned ratings for {len(data.keys())} teams")
            return data
    print(f"\033[93m[API GET /api/squad-ratings WARNING]\033[0m Squad ratings file not found at {ratings_file}")
    return {}

class ContextRequest(BaseModel):
    team_a: str
    team_b: str
    roster_a: list
    roster_b: list

@app.get("/api/fixtures")
def get_fixtures():
    try:
        print("\033[96m[API GET /api/fixtures]\033[0m Fetching tournament matches schedule")
        res = dynamic_adjuster.get_upcoming_fixtures()
        print(f"\033[96m[API GET /api/fixtures]\033[0m Returned {len(res)} fixtures")
        return res
    except Exception as e:
        print(f"\033[91m[API GET /api/fixtures ERROR]\033[0m {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/match-context")
def get_match_context(req: ContextRequest):
    try:
        print(f"\033[96m[API POST /api/match-context]\033[0m Context scan request received for {req.team_a} vs {req.team_b}")
        res = dynamic_adjuster.analyze_match_squads(req.team_a, req.team_b, req.roster_a, req.roster_b)
        print(f"\033[96m[API POST /api/match-context]\033[0m Completed analysis. Injured/Out count - {req.team_a}: {len(res['team_a_injured'])}, {req.team_b}: {len(res['team_b_injured'])}")
        return res
    except Exception as e:
        print(f"\033[91m[API POST /api/match-context ERROR]\033[0m {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

class RefreshSquadRequest(BaseModel):
    team: str

@app.post("/api/squad/refresh")
def refresh_squad(req: RefreshSquadRequest):
    try:
        print(f"\033[96m[API POST /api/squad/refresh]\033[0m Refresh request received for team: {req.team}")
        squad_players = dynamic_adjuster.fetch_live_squad(req.team)
        if not squad_players:
            print(f"\033[91m[API POST /api/squad/refresh ERROR]\033[0m Could not retrieve live squad for {req.team}")
            raise HTTPException(status_code=404, detail=f"Could not retrieve live squad for {req.team} from Wikipedia.")
            
        dynamic_adjuster.update_squad_files(req.team, squad_players)
        
        # Update in-memory poisson_model ratings cache
        if poisson_model is not None:
            new_ratings = dynamic_adjuster.calculate_ratings(squad_players)
            poisson_model.squad_ratings[req.team] = new_ratings
            
        print(f"\033[96m[API POST /api/squad/refresh]\033[0m Refreshed {req.team} successfully. Squad size: {len(squad_players)}")
        return {
            "status": "success",
            "squad": squad_players,
            "ratings": dynamic_adjuster.calculate_ratings(squad_players)
        }
    except Exception as e:
        print(f"\033[91m[API POST /api/squad/refresh ERROR]\033[0m {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


