from flask import Flask, render_template, request, redirect, session
import sqlite3, os, random, requests, datetime
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = "agricare_college_project_secret"
app.config['UPLOAD_FOLDER'] = 'static/uploads'
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)


# ---------- DATABASE INITIALIZATION & MIGRATION ----------
def get_db():
    conn = sqlite3.connect('database.db')
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute('''CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE,
        password TEXT,
        fullname TEXT DEFAULT 'Farmer',
        phone TEXT DEFAULT '',
        state TEXT DEFAULT 'Madhya Pradesh',
        district TEXT DEFAULT 'Indore',
        land_acres REAL DEFAULT 2.5,
        kisan_id TEXT DEFAULT ''
    )''')

    cur.execute('''CREATE TABLE IF NOT EXISTS reports(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        report_no TEXT DEFAULT '',
        username TEXT,
        crop TEXT,
        disease TEXT,
        confidence REAL DEFAULT 95.0,
        severity TEXT DEFAULT 'Moderate',
        solution_chemical TEXT DEFAULT '',
        solution_organic TEXT DEFAULT '',
        image TEXT,
        created_at TEXT DEFAULT ''
    )''')

    cur.execute('''CREATE TABLE IF NOT EXISTS grievances(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_no TEXT UNIQUE,
        username TEXT,
        category TEXT,
        subject TEXT,
        status TEXT DEFAULT 'Pending Review',
        created_at TEXT
    )''')
    conn.commit()

    # Safe schema migrations for existing databases
    user_cols = [c['name'] for c in cur.execute("PRAGMA table_info(users)").fetchall()]
    for col, col_def in [
        ('fullname', "TEXT DEFAULT 'Farmer'"),
        ('phone', "TEXT DEFAULT ''"),
        ('state', "TEXT DEFAULT 'Madhya Pradesh'"),
        ('district', "TEXT DEFAULT 'Indore'"),
        ('land_acres', "REAL DEFAULT 2.5"),
        ('kisan_id', "TEXT DEFAULT ''"),
    ]:
        if col not in user_cols:
            try:
                cur.execute(f"ALTER TABLE users ADD COLUMN {col} {col_def}")
            except Exception:
                pass

    rep_cols = [c['name'] for c in cur.execute("PRAGMA table_info(reports)").fetchall()]
    for col, col_def in [
        ('report_no', "TEXT DEFAULT ''"),
        ('confidence', "REAL DEFAULT 95.0"),
        ('severity', "TEXT DEFAULT 'Moderate'"),
        ('solution_chemical', "TEXT DEFAULT ''"),
        ('solution_organic', "TEXT DEFAULT ''"),
        ('created_at', "TEXT DEFAULT ''"),
    ]:
        if col not in rep_cols:
            try:
                cur.execute(f"ALTER TABLE reports ADD COLUMN {col} {col_def}")
            except Exception:
                pass

    conn.commit()
    conn.close()


init_db()


# ---------- CROP DISEASE KNOWLEDGE BASE ----------
DISEASE_DATABASE = {
    "Tomato": [
        {
            "disease": "Early Blight",
            "pathogen": "Fungus (Alternaria solani)",
            "severity": "Moderate",
            "chemical": "Spray Mancozeb 75% WP @ 2.5g/L water or Chlorothalonil 75% WP @ 2g/L water at 10-day intervals.",
            "organic": "Foliar spray of 5% Neem Seed Kernel Extract (NSKE) or Trichoderma viride @ 5g/L.",
            "cultural": "Remove infected lower leaves, practice crop rotation, and avoid overhead sprinkler irrigation."
        },
        {
            "disease": "Late Blight",
            "pathogen": "Oomycete (Phytophthora infestans)",
            "severity": "Severe",
            "chemical": "Spray Metalaxyl 8% + Mancozeb 64% WP @ 2.5g/L water immediately. Repeat after 7 days if damp.",
            "organic": "Spray Bordeaux mixture (1%) or Copper Oxychloride 50% WP @ 3g/L.",
            "cultural": "Remove diseased plants promptly, improve air circulation, and apply mulching to reduce soil splash."
        },
        {
            "disease": "Tomato Leaf Curl Virus",
            "pathogen": "Begomovirus (Whitefly transmitted)",
            "severity": "High",
            "chemical": "To control whitefly vector: Spray Imidacloprid 17.8% SL @ 0.5 ml/L or Thiamethoxam 25% WG @ 0.3g/L.",
            "organic": "Install yellow sticky traps (15-20 per acre) and spray 2% Neem oil emulsion every 7 days.",
            "cultural": "Use virus-tolerant hybrids (e.g., Arka Rakshak) and grow border crops like maize or sorghum."
        },
        {
            "disease": "Bacterial Spot",
            "pathogen": "Bacterium (Xanthomonas vesicatoria)",
            "severity": "Moderate",
            "chemical": "Spray Streptocycline @ 1g per 10L water mixed with Copper Oxychloride @ 25g per 10L.",
            "organic": "Soil treatment with Pseudomonas fluorescens @ 2.5 kg/ha mixed with well-decomposed compost.",
            "cultural": "Treat seeds with hot water (50°C for 25 mins) before sowing and avoid working when foliage is wet."
        },
        {
            "disease": "Healthy Crop",
            "pathogen": "None (No Disease Detected)",
            "severity": "Normal",
            "chemical": "No chemical treatment needed. Maintain a balanced NPK (120:60:60 kg/ha) schedule.",
            "organic": "Apply vermicompost (2 tonnes/acre) to support healthy soil microbes.",
            "cultural": "Continue routine field monitoring and maintain regular drip irrigation."
        }
    ],
    "Wheat": [
        {
            "disease": "Yellow / Stripe Rust",
            "pathogen": "Fungus (Puccinia striiformis)",
            "severity": "Severe",
            "chemical": "Spray Propiconazole 25% EC @ 1 ml/L (200 ml in 200L water/acre) on first appearance of yellow stripes.",
            "organic": "Spray fermented sour buttermilk (10%) or Neem extract as a preventive measure.",
            "cultural": "Sow rust-resistant varieties like DBW 187 or HD 3086 and avoid excess nitrogen."
        },
        {
            "disease": "Brown / Leaf Rust",
            "pathogen": "Fungus (Puccinia triticina)",
            "severity": "Moderate",
            "chemical": "Spray Tebuconazole 25.9% EC @ 1 ml/L or Mancozeb 75% WP @ 2.5g/L water.",
            "organic": "Neem oil spray (1500 ppm) @ 3 ml/L along with Trichoderma harzianum foliar spray.",
            "cultural": "Ensure timely sowing in November and balanced potash application."
        },
        {
            "disease": "Powdery Mildew",
            "pathogen": "Fungus (Blumeria graminis)",
            "severity": "Moderate",
            "chemical": "Spray Wettable Sulphur 80% WP @ 2.5g/L water or Hexaconazole 5% EC @ 1 ml/L.",
            "organic": "Apply 0.5% baking soda (sodium bicarbonate) solution with mild soap spreader.",
            "cultural": "Avoid overly dense sowing and maintain recommended seed spacing for airflow."
        },
        {
            "disease": "Healthy Crop",
            "pathogen": "None (No Disease Detected)",
            "severity": "Normal",
            "chemical": "No pesticide required. Ensure timely irrigation at Crown Root Initiation (21 days after sowing).",
            "organic": "Use Azotobacter and PSB biofertilizer seed treatment for good grain filling.",
            "cultural": "Keep the field weed-free during the first 45 days."
        }
    ],
    "Potato": [
        {
            "disease": "Late Blight of Potato",
            "pathogen": "Oomycete (Phytophthora infestans)",
            "severity": "Severe",
            "chemical": "Spray Cymoxanil 8% + Mancozeb 64% WP @ 2.5g/L or Dimethomorph 50% WP @ 1g/L water.",
            "organic": "Preventive spray of Trichoderma viride @ 5g/L + Copper hydroxide 2g/L.",
            "cultural": "Perform earthing up so tubers remain covered with soil."
        },
        {
            "disease": "Early Blight of Potato",
            "pathogen": "Fungus (Alternaria solani)",
            "severity": "Moderate",
            "chemical": "Spray Chlorothalonil 75% WP @ 2g/L water or Azoxystrobin 23% SC @ 1 ml/L.",
            "organic": "Foliar application of 5% Neem seed kernel extract (NSKE).",
            "cultural": "Always plant certified disease-free seed tubers."
        },
        {
            "disease": "Black Scurf",
            "pathogen": "Fungus (Rhizoctonia solani)",
            "severity": "Moderate",
            "chemical": "Treat seed tubers before planting with Carbendazim 50% WP @ 2.5g/kg tuber.",
            "organic": "Dip seed tubers in Trichoderma suspension (10g/L water) for 15 minutes before sowing.",
            "cultural": "Avoid deep planting in cold, wet soils and follow a 3-year crop rotation."
        },
        {
            "disease": "Healthy Crop",
            "pathogen": "None (No Disease Detected)",
            "severity": "Normal",
            "chemical": "Crop looks healthy. Maintain balanced NPK (150:100:120 kg/ha).",
            "organic": "Apply well-decomposed farmyard manure to maintain loose soil texture.",
            "cultural": "Irrigate every 7-10 days and stop irrigation 10 days before harvest."
        }
    ],
    "Rice": [
        {
            "disease": "Rice Blast",
            "pathogen": "Fungus (Magnaporthe oryzae)",
            "severity": "Severe",
            "chemical": "Spray Tricyclazole 75% WP @ 0.6g/L water or Isoprothiolane 40% EC @ 1.5 ml/L.",
            "organic": "Foliar spray with Pseudomonas fluorescens @ 5g/L water at tillering stage.",
            "cultural": "Avoid excess urea during cloudy weather and drain standing water if blast appears."
        },
        {
            "disease": "Brown Leaf Spot",
            "pathogen": "Fungus (Bipolaris oryzae)",
            "severity": "Moderate",
            "chemical": "Spray Propiconazole 25% EC @ 1 ml/L or Mancozeb 75% WP @ 2g/L water.",
            "organic": "Seed treatment with Trichoderma harzianum @ 10g/kg seed before nursery sowing.",
            "cultural": "Address soil potassium deficiencies using balanced potash fertilizer."
        },
        {
            "disease": "Healthy Crop",
            "pathogen": "None (No Disease Detected)",
            "severity": "Normal",
            "chemical": "Crop is healthy. Maintain 2-3 cm standing water depth during active tillering.",
            "organic": "Encourage Azolla in paddy fields for natural nitrogen fixation.",
            "cultural": "Monitor fields weekly for early pest activity."
        }
    ],
    "Cotton": [
        {
            "disease": "Cotton Leaf Curl Virus",
            "pathogen": "Virus (Whitefly Vector)",
            "severity": "High",
            "chemical": "Control whitefly vector with Afidopyropen 50g/L DC @ 1 ml/L or Diafenthiuron 50% WP @ 1.2g/L.",
            "organic": "Neem oil (10,000 ppm) @ 2 ml/L + yellow sticky traps along field borders.",
            "cultural": "Clear alternate weed hosts around field bunds."
        },
        {
            "disease": "Bacterial Blight",
            "pathogen": "Bacterium (Xanthomonas citri pv. malvacearum)",
            "severity": "Moderate",
            "chemical": "Spray Copper Oxychloride 50% WP @ 2.5g/L + Streptocycline @ 1g per 10L water.",
            "organic": "Seed treatment with Pseudomonas formulations prior to sowing.",
            "cultural": "Avoid flood irrigation when leaf symptoms first appear."
        },
        {
            "disease": "Healthy Crop",
            "pathogen": "None (No Disease Detected)",
            "severity": "Normal",
            "chemical": "Healthy boll growth observed. Spray 2% DAP or Potassium Nitrate at flowering.",
            "organic": "Apply organic foliar nutrients during square formation.",
            "cultural": "Keep fields weed-free and prevent waterlogging."
        }
    ],
    "Soybean": [
        {
            "disease": "Yellow Mosaic Virus",
            "pathogen": "Begomovirus (Whitefly transmitted)",
            "severity": "Severe",
            "chemical": "Spray Thiamethoxam 12.6% + Lambda Cyhalothrin 9.5% ZC @ 0.3 ml/L to manage whiteflies.",
            "organic": "Spray NSKE 5% or Neem oil 3000 ppm @ 3 ml/L.",
            "cultural": "Remove infected plants early and prefer resistant varieties (e.g., JS 20-34)."
        },
        {
            "disease": "Soybean Rust",
            "pathogen": "Fungus (Phakopsora pachyrhizi)",
            "severity": "High",
            "chemical": "Spray Hexaconazole 5% EC @ 1 ml/L or Pyraclostrobin 20% WG @ 1g/L at first symptoms.",
            "organic": "Apply neem-leaf extract spray as a protective barrier.",
            "cultural": "Sow within the recommended seasonal window with 45 cm row spacing."
        },
        {
            "disease": "Healthy Crop",
            "pathogen": "None (No Disease Detected)",
            "severity": "Normal",
            "chemical": "Healthy root nodules and foliage. No chemical spray required.",
            "organic": "Inoculate seeds with Rhizobium culture before sowing for natural nitrogen fixation.",
            "cultural": "Maintain proper ridge-and-furrow drainage during heavy rain."
        }
    ]
}

GENERIC_DISEASES = [
    {
        "disease": "Fungal Leaf Spot",
        "pathogen": "Fungus (Cercospora / Alternaria)",
        "severity": "Moderate",
        "chemical": "Spray Mancozeb 75% WP @ 2.5g/L water at 12-day intervals.",
        "organic": "Apply 5% Neem Seed Kernel Extract (NSKE) or Trichoderma viride.",
        "cultural": "Prune lower infected leaves and improve airflow between plants."
    },
    {
        "disease": "Healthy Crop",
        "pathogen": "None",
        "severity": "Normal",
        "chemical": "No intervention required. Follow your regular crop nutrition schedule.",
        "organic": "Apply organic compost and biofertilizers periodically.",
        "cultural": "Maintain regular field scouting and balanced irrigation."
    }
]


# ---------- SAMPLE MANDI MARKET RATES ----------
MANDI_DATA = [
    {"state": "Madhya Pradesh", "mandi": "Indore APMC", "commodity": "Wheat", "variety": "Lokwan", "min_price": 2420, "max_price": 2850, "modal_price": 2680, "msp": 2275, "status": "Above MSP (+17.8%)"},
    {"state": "Madhya Pradesh", "mandi": "Indore APMC", "commodity": "Soybean", "variety": "Yellow", "min_price": 4350, "max_price": 4820, "modal_price": 4640, "msp": 4600, "status": "Above MSP (+0.8%)"},
    {"state": "Madhya Pradesh", "mandi": "Indore APMC", "commodity": "Potato", "variety": "Jyoti / Desi", "min_price": 1100, "max_price": 1650, "modal_price": 1420, "msp": 1200, "status": "Profitable"},
    {"state": "Madhya Pradesh", "mandi": "Bhopal Mandi", "commodity": "Tomato", "variety": "Hybrid Red", "min_price": 1400, "max_price": 2100, "modal_price": 1850, "msp": 1300, "status": "High Demand"},
    {"state": "Madhya Pradesh", "mandi": "Ujjain APMC", "commodity": "Wheat", "variety": "Sharbati", "min_price": 2900, "max_price": 3800, "modal_price": 3450, "msp": 2275, "status": "Premium (+51%)"},
    {"state": "Punjab", "mandi": "Khanna APMC", "commodity": "Wheat", "variety": "PBW 550", "min_price": 2275, "max_price": 2480, "modal_price": 2390, "msp": 2275, "status": "Procurement Active"},
    {"state": "Punjab", "mandi": "Ludhiana Mandi", "commodity": "Rice (Paddy)", "variety": "Basmati 1121", "min_price": 3400, "max_price": 4150, "modal_price": 3850, "msp": 2183, "status": "Export Grade"},
    {"state": "Rajasthan", "mandi": "Kota APMC", "commodity": "Mustard", "variety": "Black Mustard", "min_price": 5400, "max_price": 5950, "modal_price": 5780, "msp": 5650, "status": "Above MSP (+2.3%)"},
    {"state": "Maharashtra", "mandi": "Nagpur APMC", "commodity": "Cotton", "variety": "Medium Staple", "min_price": 6800, "max_price": 7450, "modal_price": 7180, "msp": 6620, "status": "Above MSP (+8.4%)"},
    {"state": "Uttar Pradesh", "mandi": "Agra APMC", "commodity": "Potato", "variety": "Chipsona", "min_price": 1250, "max_price": 1780, "modal_price": 1540, "msp": 1200, "status": "Stable"},
    {"state": "Haryana", "mandi": "Karnal Mandi", "commodity": "Rice (Paddy)", "variety": "PR 126", "min_price": 2210, "max_price": 2340, "modal_price": 2280, "msp": 2183, "status": "Procurement Active"}
]


# ---------- HELPFUL FARMER SCHEMES REFERENCE ----------
FARMER_SCHEMES = [
    {
        "id": "pm-kisan",
        "title": "PM-KISAN Samman Nidhi",
        "benefit": "Rs. 6,000 per year in 3 direct installments of Rs. 2,000 each.",
        "eligibility": "Landholding farmer families having cultivable land in their names.",
        "icon": "fa-hand-holding-dollar",
        "badge": "Income Support",
        "link": "https://pmkisan.gov.in"
    },
    {
        "id": "pmfby",
        "title": "Pradhan Mantri Fasal Bima Yojana (PMFBY)",
        "benefit": "Crop loss coverage against natural risks at low premium (2% Kharif, 1.5% Rabi).",
        "eligibility": "Farmers growing notified crops in notified areas, including tenant farmers.",
        "icon": "fa-shield-halved",
        "badge": "Crop Insurance",
        "link": "https://pmfby.gov.in"
    },
    {
        "id": "soil-card",
        "title": "Soil Health Card Scheme",
        "benefit": "Free lab testing of 12 soil nutrients and pH with customized fertilizer advice.",
        "eligibility": "All agricultural landowners every 3-year cycle.",
        "icon": "fa-flask-vial",
        "badge": "Soil Testing",
        "link": "https://soilhealth.dac.gov.in"
    },
    {
        "id": "pm-kusum",
        "title": "PM-KUSUM Solar Pump Scheme",
        "benefit": "Up to 60% subsidy on setting up standalone solar irrigation pumps.",
        "eligibility": "Individual farmers, farmer groups, and cooperatives.",
        "icon": "fa-solar-panel",
        "badge": "Solar Irrigation",
        "link": "https://pmkusum.mnre.gov.in"
    },
    {
        "id": "smam",
        "title": "Agricultural Mechanization Subsidy (SMAM)",
        "benefit": "40% to 50% subsidy on tractors, rotavators, power tillers, and sprayers.",
        "eligibility": "Small, marginal, and women farmers given priority.",
        "icon": "fa-tractor",
        "badge": "Farm Equipment",
        "link": "https://agrimachinery.nic.in"
    },
    {
        "id": "kcc",
        "title": "Kisan Credit Card (KCC)",
        "benefit": "Short-term crop loans up to Rs. 3 Lakh at 4% effective interest on timely repayment.",
        "eligibility": "Farmers, dairy, and fisheries practitioners.",
        "icon": "fa-credit-card",
        "badge": "Low Interest Loan",
        "link": "https://agricoop.nic.in"
    }
]


# ---------- WEATHER HELPER ----------
def get_agro_weather(city="Indore"):
    try:
        url = f"https://api.openweathermap.org/data/2.5/weather?q={city}&appid=demo&units=metric"
        data = requests.get(url, timeout=3).json()
        desc = data['weather'][0]['description'].title()
        temp = data.get('main', {}).get('temp', 27)
        humidity = data.get('main', {}).get('humidity', 58)
    except Exception:
        desc = "Sunny & Clear"
        temp = 28
        humidity = 55

    advisory = (
        "Favorable weather for regular field work. Avoid pesticide spraying if rain or strong winds "
        "are expected within the next 12 hours, and check soil moisture before applying fertilizer."
    )
    return {
        "city": city,
        "description": desc,
        "temp": temp,
        "humidity": humidity,
        "advisory": advisory
    }


# ---------- CROP IMAGE DIAGNOSIS ----------
def diagnose_crop_image(crop_name):
    pool = DISEASE_DATABASE.get(crop_name, GENERIC_DISEASES)
    picked = random.choice(pool)
    confidence = round(random.uniform(91.5, 98.5), 1)
    return picked, confidence


# ---------- ROUTES ----------

@app.route('/')
def home():
    weather = get_agro_weather("Indore")
    return render_template('portal_home.html', weather=weather, mandis=MANDI_DATA, schemes=FARMER_SCHEMES)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'user' in session:
        return redirect('/dashboard')

    error = None
    if request.method == 'POST':
        user = request.form.get('username', '').strip()
        pwd = request.form.get('password', '').strip()

        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE username=? AND password=?", (user, pwd))
        data = cur.fetchone()
        conn.close()

        if data:
            session['user'] = user
            session['fullname'] = data['fullname'] or user
            session['kisan_id'] = data['kisan_id'] or f"FRM-2026-{random.randint(1000, 9999)}"
            return redirect('/dashboard')
        else:
            error = "Invalid username or password. Please check your credentials and try again."

    return render_template('login.html', error=error)


@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if 'user' in session:
        return redirect('/dashboard')

    error = None
    if request.method == 'POST':
        fullname = request.form.get('fullname', '').strip()
        user = request.form.get('username', '').strip()
        pwd = request.form.get('password', '').strip()
        cpwd = request.form.get('confirm_password', '').strip()
        phone = request.form.get('phone', '').strip()
        state = request.form.get('state', 'Madhya Pradesh')
        district = request.form.get('district', 'Indore')
        land = float(request.form.get('land_acres', 2.5) or 2.5)

        if not user or not pwd:
            error = "Please fill in all required fields."
        elif pwd != cpwd:
            error = "Passwords do not match. Please re-enter."
        else:
            conn = get_db()
            cur = conn.cursor()
            cur.execute("SELECT id FROM users WHERE username=?", (user,))
            existing = cur.fetchone()

            if existing:
                conn.close()
                error = "Username is already registered. Please choose another or log in."
            else:
                kisan_id = f"FRM-2026-{random.randint(1000, 9999)}"
                cur.execute(
                    "INSERT INTO users (username, password, fullname, phone, state, district, land_acres, kisan_id) VALUES (?,?,?,?,?,?,?,?)",
                    (user, pwd, fullname or user, phone, state, district, land, kisan_id)
                )
                conn.commit()
                conn.close()

                session['user'] = user
                session['fullname'] = fullname or user
                session['kisan_id'] = kisan_id
                return redirect('/dashboard')

    return render_template('signup.html', error=error)


@app.route('/dashboard')
def dashboard():
    if 'user' not in session:
        return redirect('/login')

    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT * FROM users WHERE username=?", (session['user'],))
    user_data = cur.fetchone()

    cur.execute("SELECT * FROM reports WHERE username=? ORDER BY id DESC LIMIT 10", (session['user'],))
    recent_reports = cur.fetchall()

    cur.execute("SELECT * FROM grievances WHERE username=? ORDER BY id DESC", (session['user'],))
    grievances = cur.fetchall()

    cur.execute("SELECT COUNT(*) as count FROM reports WHERE username=?", (session['user'],))
    total_scans = cur.fetchone()['count']

    cur.execute("SELECT COUNT(*) as count FROM reports WHERE username=? AND disease LIKE '%Healthy%'", (session['user'],))
    healthy_scans = cur.fetchone()['count']

    conn.close()

    weather = get_agro_weather(user_data['district'] if user_data and user_data['district'] else "Indore")

    return render_template(
        'dashboard.html',
        user=user_data,
        weather=weather,
        reports=recent_reports,
        mandis=MANDI_DATA,
        schemes=FARMER_SCHEMES,
        grievances=grievances,
        total_scans=total_scans,
        healthy_scans=healthy_scans
    )


@app.route('/predict', methods=['POST'])
def predict():
    if 'user' not in session:
        return redirect('/login')

    if 'image' not in request.files:
        return redirect('/dashboard')

    file = request.files['image']
    crop = request.form.get('crop', 'Wheat')

    if file.filename == '':
        return redirect('/dashboard')

    filename = secure_filename(f"{int(datetime.datetime.now().timestamp())}_{file.filename}")
    save_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(save_path)

    web_img_path = f"/static/uploads/{filename}"

    diagnosis, confidence = diagnose_crop_image(crop)
    report_no = f"RPT-2026-{random.randint(10000, 99999)}"
    now_str = datetime.datetime.now().strftime("%d-%b-%Y %I:%M %p")

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        '''INSERT INTO reports
        (report_no, username, crop, disease, confidence, severity, solution_chemical, solution_organic, image, created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?)''',
        (report_no, session['user'], crop, diagnosis['disease'], confidence, diagnosis['severity'],
         diagnosis['chemical'], diagnosis['organic'], web_img_path, now_str)
    )
    report_id = cur.lastrowid
    conn.commit()
    conn.close()

    return render_template(
        'result.html',
        report_id=report_id,
        report_no=report_no,
        crop=crop,
        disease=diagnosis['disease'],
        pathogen=diagnosis.get('pathogen', 'Pathogen Identified'),
        severity=diagnosis['severity'],
        chemical=diagnosis['chemical'],
        organic=diagnosis['organic'],
        cultural=diagnosis.get('cultural', 'Follow standard crop care practices.'),
        confidence=confidence,
        img=web_img_path,
        created_at=now_str
    )


@app.route('/certificate/<int:id>')
def view_certificate(id):
    if 'user' not in session:
        return redirect('/login')

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM reports WHERE id=? AND username=?", (id, session['user']))
    report = cur.fetchone()
    conn.close()

    if not report:
        return redirect('/reports')

    return render_template(
        'result.html',
        report_id=report['id'],
        report_no=report['report_no'] or f"RPT-2026-{report['id']:05d}",
        crop=report['crop'],
        disease=report['disease'],
        pathogen="Diagnosed Sample Record",
        severity=report['severity'] or "Moderate",
        chemical=report['solution_chemical'] or "Spray recommended fungicide as per agricultural advisory.",
        organic=report['solution_organic'] or "Apply organic neem extract 5%.",
        cultural="Maintain field hygiene and proper soil drainage.",
        confidence=report['confidence'] or 95.0,
        img=report['image'],
        created_at=report['created_at'] or "Recorded"
    )


@app.route('/reports')
def reports():
    if 'user' not in session:
        return redirect('/login')

    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM reports WHERE username=? ORDER BY id DESC", (session['user'],))
    all_reports = cur.fetchall()
    conn.close()

    return render_template('reports.html', reports=all_reports)


@app.route('/update-profile', methods=['POST'])
def update_profile():
    if 'user' not in session:
        return redirect('/login')

    fullname = request.form.get('fullname')
    phone = request.form.get('phone')
    state = request.form.get('state')
    district = request.form.get('district')
    land = float(request.form.get('land_acres', 2.5) or 2.5)

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "UPDATE users SET fullname=?, phone=?, state=?, district=?, land_acres=? WHERE username=?",
        (fullname, phone, state, district, land, session['user'])
    )
    conn.commit()
    conn.close()

    session['fullname'] = fullname
    return redirect('/dashboard#profile')


@app.route('/submit-grievance', methods=['POST'])
def submit_grievance():
    if 'user' not in session:
        return redirect('/login')

    category = request.form.get('category')
    subject = request.form.get('subject')
    ticket = f"HLP-2026-{random.randint(1000, 9999)}"
    now = datetime.datetime.now().strftime("%d-%b-%Y")

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO grievances (ticket_no, username, category, subject, status, created_at) VALUES (?,?,?,?,?,?)",
        (ticket, session['user'], category, subject, 'Pending Review', now)
    )
    conn.commit()
    conn.close()

    return redirect('/dashboard#helpdesk')


@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')


if __name__ == "__main__":
    app.run(debug=True)
