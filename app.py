# app.py
import os
import json
from datetime import datetime
from dotenv import load_dotenv
from flask import Flask, jsonify, request, render_template, send_from_directory
from flask_cors import CORS
import requests
from sqlalchemy import create_engine, Column, Integer, Text, Float
from sqlalchemy.orm import declarative_base, sessionmaker

# load .env
load_dotenv()

OPENWEATHERMAP_API_KEY = os.getenv('OPENWEATHERMAP_API_KEY')
ORS_API_KEY = os.getenv('ORS_API_KEY')
NEWSDATA_API_KEY = os.getenv('NEWSDATA_API_KEY')
DATABASE_URL = os.getenv('DATABASE_URL', 'sqlite:///./dashboard.db')

# SQLAlchemy setup
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()

class Calendar(Base):
    __tablename__ = 'calendar'
    id = Column(Integer, primary_key=True, index=True)
    title = Column(Text, nullable=False)
    start_iso = Column(Text, nullable=False)
    end_iso = Column(Text)
    notes = Column(Text)

class WellbeingLog(Base):
    __tablename__ = 'wellbeing_log'
    id = Column(Integer, primary_key=True, index=True)
    date_iso = Column(Text, nullable=False)
    mood = Column(Integer)
    notes = Column(Text)

class CO2History(Base):
    __tablename__ = 'co2_history'
    id = Column(Integer, primary_key=True, index=True)
    date_iso = Column(Text, nullable=False)
    mode_from = Column(Text)
    mode_to = Column(Text)
    distance_km = Column(Float)
    co2_saved_grams = Column(Float)

Base.metadata.create_all(bind=engine)

app = Flask(__name__, static_folder='static', template_folder='templates')
CORS(app)  # allow cross-origin (safe if deployed carefully)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/ping')
def ping():
    return jsonify({"ok": True})

# Weather + Air Pollution (OpenWeatherMap)
@app.route('/api/weather')
def weather():
    lat = request.args.get('lat')
    lon = request.args.get('lon')
    if not lat or not lon:
        return jsonify({"error": "lat & lon required"}), 400
    try:
        weather_url = 'https://api.openweathermap.org/data/2.5/weather'
        air_url = 'http://api.openweathermap.org/data/2.5/air_pollution'
        wresp = requests.get(weather_url, params={'lat': lat, 'lon': lon, 'appid': OPENWEATHERMAP_API_KEY, 'units': 'metric'}, timeout=10)
        aresp = requests.get(air_url, params={'lat': lat, 'lon': lon, 'appid': OPENWEATHERMAP_API_KEY}, timeout=10)
        return jsonify({"weather": wresp.json(), "air": aresp.json()})
    except Exception as e:
        return jsonify({"error": "weather fetch failed", "details": str(e)}), 500

# Routing (OpenRouteService)
@app.route('/api/route', methods=['GET', 'POST'])
def route():
    # Accept GET with start & end as "lat,lon" strings and profile parameter
    start = request.args.get('start')
    end = request.args.get('end')
    profile = request.args.get('profile', 'driving-car')
    if not start or not end:
        return jsonify({"error": "start & end required (format: lat,lon)"}), 400
    try:
        # convert "lat,lon" -> [lon, lat]
        def to_lonlatpair(s):
            lat_str, lon_str = s.split(',')
            return [float(lon_str.strip()), float(lat_str.strip())]
        coords = [to_lonlatpair(start), to_lonlatpair(end)]
        url = f'https://api.openrouteservice.org/v2/directions/{profile}/geojson'
        headers = {'Authorization': ORS_API_KEY, 'Content-Type': 'application/json'}
        body = {"coordinates": coords}
        resp = requests.post(url, headers=headers, json=body, timeout=15)
        data = resp.json()
        # extract summary if present
        summary = {}
        try:
            summary = data['features'][0]['properties'].get('summary', {})
        except Exception:
            summary = {}
        distance_m = summary.get('distance', 0)
        duration_s = summary.get('duration', 0)
        distance_km = distance_m / 1000.0

        # CO2 simple model (grams per km)
        CO2_FACTORS = {
            'driving-car': 170,
            'cycling-regular': 0,
            'foot-walking': 0,
            'driving-hgv': 400,
            'cycling-electric': 12
        }
        factor = CO2_FACTORS.get(profile, 170)
        co2_grams = distance_km * factor

        return jsonify({
            "summary": {"distance_m": distance_m, "duration_s": duration_s, "distance_km": distance_km},
            "co2_estimate_grams": co2_grams,
            "geojson": data
        })
    except Exception as e:
        return jsonify({"error": "route fetch failed", "details": str(e)}), 500

# News (NewsData.io)
@app.route('/api/news')
def news():
    q = request.args.get('q', 'general')
    try:
        url = 'https://newsdata.io/api/1/news'
        params = {'apikey': NEWSDATA_API_KEY, 'q': q, 'language': 'en'}
        resp = requests.get(url, params=params, timeout=10)
        data = resp.json()
        results = data.get('results', [])
        # pick a "good news" article heuristically (fallback to first)
        good = None
        for r in results:
            cats = r.get('category', [])
            if isinstance(cats, list) and ('entertainment' in cats or 'science' in cats or 'health' in cats):
                good = r
                break
        if not good and results:
            good = results[0]
        return jsonify({"headlines": results[:12], "good_news": good})
    except Exception as e:
        return jsonify({"error": "news fetch failed", "details": str(e)}), 500

# Calendar endpoints
@app.route('/api/calendar', methods=['GET', 'POST'])
def calendar_list_create():
    session = SessionLocal()
    if request.method == 'GET':
        rows = session.query(Calendar).order_by(Calendar.start_iso).limit(50).all()
        out = [{"id": r.id, "title": r.title, "start_iso": r.start_iso, "end_iso": r.end_iso, "notes": r.notes} for r in rows]
        session.close()
        return jsonify(out)
    else:
        payload = request.get_json() or {}
        title = payload.get('title')
        start_iso = payload.get('start_iso')
        end_iso = payload.get('end_iso')
        notes = payload.get('notes', '')
        if not title or not start_iso:
            return jsonify({"error": "title & start_iso required"}), 400
        row = Calendar(title=title, start_iso=start_iso, end_iso=end_iso, notes=notes)
        session.add(row)
        session.commit()
        new_id = row.id
        session.close()
        return jsonify({"id": new_id})

@app.route('/api/calendar/<int:item_id>', methods=['DELETE'])
def calendar_delete(item_id):
    session = SessionLocal()
    row = session.query(Calendar).get(item_id)
    if row:
        session.delete(row)
        session.commit()
        session.close()
        return jsonify({"ok": True})
    session.close()
    return jsonify({"error": "not found"}), 404

# Wellbeing
@app.route('/api/wellbeing', methods=['GET','POST'])
def wellbeing():
    session = SessionLocal()
    if request.method == 'GET':
        rows = session.query(WellbeingLog).order_by(WellbeingLog.date_iso.desc()).limit(50).all()
        out = [{"id": r.id, "date_iso": r.date_iso, "mood": r.mood, "notes": r.notes} for r in rows]
        session.close()
        return jsonify(out)
    else:
        payload = request.get_json() or {}
        date_iso = payload.get('date_iso', datetime.utcnow().isoformat())
        mood = payload.get('mood')
        notes = payload.get('notes', '')
        row = WellbeingLog(date_iso=date_iso, mood=mood, notes=notes)
        session.add(row)
        session.commit()
        new_id = row.id
        session.close()
        return jsonify({"id": new_id})

# CO2 history
@app.route('/api/co2/record', methods=['POST'])
def co2_record():
    payload = request.get_json() or {}
    session = SessionLocal()
    row = CO2History(
        date_iso=payload.get('date_iso', datetime.utcnow().isoformat()),
        mode_from=payload.get('mode_from'),
        mode_to=payload.get('mode_to'),
        distance_km=payload.get('distance_km', 0),
        co2_saved_grams=payload.get('co2_saved_grams', 0)
    )
    session.add(row)
    session.commit()
    new_id = row.id
    session.close()
    return jsonify({"id": new_id})

@app.route('/api/co2/history', methods=['GET'])
def co2_history():
    session = SessionLocal()
    rows = session.query(CO2History).order_by(CO2History.date_iso.desc()).limit(100).all()
    out = [{"id": r.id, "date_iso": r.date_iso, "mode_from": r.mode_from, "mode_to": r.mode_to,
            "distance_km": r.distance_km, "co2_saved_grams": r.co2_saved_grams} for r in rows]
    session.close()
    return jsonify(out)

if __name__ == "__main__":
    from waitress import serve
    serve(app, host="0.0.0.0", port=5001)

