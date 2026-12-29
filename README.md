# World Cup Predictor

Monte Carlo tournament simulator combining Elo ratings, Poisson goal models, and historical international match data with a local web UI.

## Structure

- `app/main.py` — Web server and API endpoints.
- `app/static/index.html` — Frontend for running simulations and inspecting odds.
- `model/` — `elo.py`, `poisson_model.py`, `simulator.py`, and `dynamic_adjuster.py`.
- `data/` — Match results, team ratings, and squad datasets (`download_data.py` to refresh).

## Quickstart

```bash
pip install -r requirements.txt
python run.py
```
