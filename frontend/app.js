// ===========================================================================
// Ghost Toll — Frontend Application
// ===========================================================================

// !! REPLACE THIS with your actual API Gateway URL after deployment !!
const API_BASE = "https://YOUR-API-ID.execute-api.ap-south-1.amazonaws.com/prod";

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
let map;
let plazaMarkers = [];
let routeLines = [];
let anomalyMarkers = [];
let currentResults = null;

// ---------------------------------------------------------------------------
// Map Initialization
// ---------------------------------------------------------------------------
function initMap() {
    map = L.map("map", {
        center: [22.5, 78.5],  // Center of India
        zoom: 5,
        zoomControl: true,
        attributionControl: true,
    });

    // Dark tile layer
    L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
        attribution: '&copy; <a href="https://carto.com/">CARTO</a>',
        subdomains: "abcd",
        maxZoom: 19,
    }).addTo(map);
}

// ---------------------------------------------------------------------------
// Render plazas on map
// ---------------------------------------------------------------------------
function renderPlazas(plazas) {
    // Clear existing
    plazaMarkers.forEach(m => map.removeLayer(m));
    plazaMarkers = [];

    plazas.forEach(p => {
        const marker = L.circleMarker([p.lat, p.lon], {
            radius: 3,
            fillColor: "#334155",
            fillOpacity: 0.6,
            color: "#475569",
            weight: 1,
        }).addTo(map);
        marker.bindTooltip(p.name, { className: "plaza-tooltip" });
        plazaMarkers.push(marker);
    });
}

// ---------------------------------------------------------------------------
// Render transaction route
// ---------------------------------------------------------------------------
function renderRoute(transactions) {
    // Clear existing
    routeLines.forEach(l => map.removeLayer(l));
    anomalyMarkers.forEach(m => map.removeLayer(m));
    routeLines = [];
    anomalyMarkers = [];

    if (!transactions.length) return;

    // Draw route lines
    const coords = transactions.map(t => [t.lat, t.lon]);
    const line = L.polyline(coords, {
        color: "#10b981",
        weight: 2,
        opacity: 0.5,
        dashArray: "8 6",
    }).addTo(map);
    routeLines.push(line);

    // Add transaction markers
    transactions.forEach((t, i) => {
        const marker = L.circleMarker([t.lat, t.lon], {
            radius: 5,
            fillColor: "#10b981",
            fillOpacity: 0.9,
            color: "#fff",
            weight: 1,
        }).addTo(map);
        marker.bindTooltip(`${t.plaza}<br>₹${t.amount}<br>${t.timestamp}`, {
            className: "txn-tooltip"
        });
        anomalyMarkers.push(marker);
    });

    // Fit map to route
    if (coords.length > 1) {
        map.fitBounds(L.latLngBounds(coords).pad(0.2));
    }
}

// ---------------------------------------------------------------------------
// Render anomalies
// ---------------------------------------------------------------------------
function renderAnomalies(anomalies) {
    anomalies.forEach(a => {
        const lat = a.lat || a.from_lat || a.to_lat;
        const lon = a.lon || a.from_lon || a.to_lon;
        if (!lat || !lon) return;

        // Red pulsing marker
        const marker = L.circleMarker([lat, lon], {
            radius: 10,
            fillColor: "#ff3366",
            fillOpacity: 0.8,
            color: "#ff3366",
            weight: 3,
        }).addTo(map);
        anomalyMarkers.push(marker);

        // For impossible journeys, draw a red line
        if (a.type === "IMPOSSIBLE_JOURNEY") {
            const redLine = L.polyline(
                [[a.from_lat, a.from_lon], [a.to_lat, a.to_lon]],
                { color: "#ff3366", weight: 3, opacity: 0.8, dashArray: "4 4" }
            ).addTo(map);
            routeLines.push(redLine);

            // Also add marker at the other end
            const marker2 = L.circleMarker([a.to_lat, a.to_lon], {
                radius: 10,
                fillColor: "#ff3366",
                fillOpacity: 0.8,
                color: "#ff3366",
                weight: 3,
            }).addTo(map);
            anomalyMarkers.push(marker2);
        }
    });
}

// ---------------------------------------------------------------------------
// Render results panel
// ---------------------------------------------------------------------------
function renderResults(data) {
    currentResults = data;
    const { summary, anomalies, transactions, all_plazas } = data;

    // Show all toll plazas on map
    if (all_plazas) renderPlazas(all_plazas);

    // Show route
    if (transactions) renderRoute(transactions);

    // Show anomalies on map
    if (anomalies) renderAnomalies(anomalies);

    // Update stats
    document.getElementById("stat-total").textContent = summary.total_transactions;
    document.getElementById("stat-anomalies").textContent = summary.total_anomalies;
    document.getElementById("stat-amount").textContent = `₹${summary.total_ghost_amount.toLocaleString("en-IN")}`;

    // Build anomaly list
    const listEl = document.getElementById("anomaly-list");
    listEl.innerHTML = "";

    if (anomalies.length === 0) {
        listEl.innerHTML = '<p class="muted" style="text-align:center;padding:20px;">✅ No ghost tolls found. Your transactions look clean!</p>';
    }

    anomalies.forEach((a, index) => {
        const item = document.createElement("div");
        item.className = "anomaly-item";
        item.onclick = () => showAnomalyDetail(a);

        let summaryText = "";
        switch (a.type) {
            case "IMPOSSIBLE_JOURNEY":
                summaryText = `${a.from_plaza} → ${a.to_plaza} in ${a.time_gap_minutes} min. Required speed: ${a.required_speed_kmh.toLocaleString()} km/h`;
                break;
            case "DUPLICATE_CHARGE":
                summaryText = `${a.plaza} — charged twice in ${a.time_gap_seconds}s`;
                break;
            case "WRONG_CLASS":
                summaryText = `${a.plaza} — your ${a.your_class} charged as ${a.charged_as}`;
                break;
            case "PHANTOM_TOLL":
                summaryText = `${a.plaza} (${a.state}) — ${a.nearest_other_toll_km} km from your nearest other toll`;
                break;
            case "MISSING_EXEMPTION":
                summaryText = `${a.plaza} — return trip in ${a.time_gap_hours}h charged full price`;
                break;
        }

        item.innerHTML = `
            <span class="anomaly-type ${a.type}">${a.type.replace(/_/g, " ")}</span>
            <p class="anomaly-summary">${summaryText}</p>
            <span class="anomaly-amount">Ghost charge: ₹${a.ghost_amount}</span>
        `;
        listEl.appendChild(item);
    });

    // Show results section
    document.getElementById("results-section").classList.remove("hidden");
    if (anomalies.length > 0) {
        document.getElementById("btn-dispute").classList.remove("hidden");
    }
}

// ---------------------------------------------------------------------------
// Anomaly detail modal
// ---------------------------------------------------------------------------
function showAnomalyDetail(anomaly) {
    const modal = document.getElementById("anomaly-modal");
    const content = document.getElementById("modal-content");

    let html = `<span class="anomaly-type ${anomaly.type}" style="font-size:12px;">${anomaly.type.replace(/_/g, " ")}</span>`;

    if (anomaly.type === "IMPOSSIBLE_JOURNEY") {
        html += `
            <h3>${anomaly.from_plaza} → ${anomaly.to_plaza}</h3>
            <div class="speed-visual">
                <span class="speed-number">${anomaly.required_speed_kmh.toLocaleString()}</span>
                <span class="speed-label">km/h required</span>
                <br><br>
                <span class="speed-label">Speed of sound: ${anomaly.speed_of_sound_kmh.toLocaleString()} km/h</span>
            </div>
            <div class="detail-row"><span class="detail-label">From</span><span class="detail-value">${anomaly.from_plaza} (${anomaly.from_state})</span></div>
            <div class="detail-row"><span class="detail-label">From Time</span><span class="detail-value">${anomaly.from_time}</span></div>
            <div class="detail-row"><span class="detail-label">From Amount</span><span class="detail-value">₹${anomaly.from_amount}</span></div>
            <div class="detail-row"><span class="detail-label">To</span><span class="detail-value">${anomaly.to_plaza} (${anomaly.to_state})</span></div>
            <div class="detail-row"><span class="detail-label">To Time</span><span class="detail-value">${anomaly.to_time}</span></div>
            <div class="detail-row"><span class="detail-label">To Amount</span><span class="detail-value">₹${anomaly.to_amount}</span></div>
            <div class="detail-row"><span class="detail-label">Road Distance</span><span class="detail-value danger">${anomaly.distance_km} km</span></div>
            <div class="detail-row"><span class="detail-label">Time Gap</span><span class="detail-value danger">${anomaly.time_gap_minutes} minutes</span></div>
            <div class="detail-row"><span class="detail-label">Ghost Charge</span><span class="detail-value danger">₹${anomaly.ghost_amount}</span></div>
        `;
    } else if (anomaly.type === "DUPLICATE_CHARGE") {
        html += `
            <h3>${anomaly.plaza}</h3>
            <div class="speed-visual">
                <span class="speed-number">${anomaly.time_gap_seconds}s</span>
                <span class="speed-label">between charges</span>
            </div>
            <div class="detail-row"><span class="detail-label">First Charge</span><span class="detail-value">₹${anomaly.first_amount} at ${anomaly.first_time}</span></div>
            <div class="detail-row"><span class="detail-label">Second Charge</span><span class="detail-value danger">₹${anomaly.second_amount} at ${anomaly.second_time}</span></div>
            <div class="detail-row"><span class="detail-label">Ghost Charge</span><span class="detail-value danger">₹${anomaly.ghost_amount}</span></div>
        `;
    } else if (anomaly.type === "WRONG_CLASS") {
        html += `
            <h3>${anomaly.plaza}</h3>
            <div class="detail-row"><span class="detail-label">Your Vehicle</span><span class="detail-value">${anomaly.your_class} (Class 1)</span></div>
            <div class="detail-row"><span class="detail-label">Expected Rate</span><span class="detail-value">₹${anomaly.expected_amount}</span></div>
            <div class="detail-row"><span class="detail-label">Charged As</span><span class="detail-value danger">${anomaly.charged_as}</span></div>
            <div class="detail-row"><span class="detail-label">Amount Charged</span><span class="detail-value danger">₹${anomaly.charged_amount}</span></div>
            <div class="detail-row"><span class="detail-label">Overcharge</span><span class="detail-value danger">₹${anomaly.overcharge}</span></div>
        `;
    } else if (anomaly.type === "PHANTOM_TOLL") {
        html += `
            <h3>${anomaly.plaza} — ${anomaly.state}</h3>
            <div class="speed-visual">
                <span class="speed-number">${anomaly.nearest_other_toll_km}</span>
                <span class="speed-label">km from your nearest other toll</span>
            </div>
            <div class="detail-row"><span class="detail-label">Amount</span><span class="detail-value danger">₹${anomaly.amount}</span></div>
            <div class="detail-row"><span class="detail-label">Time</span><span class="detail-value">${anomaly.time}</span></div>
        `;
    } else if (anomaly.type === "MISSING_EXEMPTION") {
        html += `
            <h3>${anomaly.plaza}</h3>
            <div class="detail-row"><span class="detail-label">First Crossing</span><span class="detail-value">₹${anomaly.first_amount} at ${anomaly.first_time}</span></div>
            <div class="detail-row"><span class="detail-label">Return Crossing</span><span class="detail-value">₹${anomaly.second_amount} at ${anomaly.second_time}</span></div>
            <div class="detail-row"><span class="detail-label">Gap</span><span class="detail-value">${anomaly.time_gap_hours} hours</span></div>
            <div class="detail-row"><span class="detail-label">Expected Discount</span><span class="detail-value danger">~₹${anomaly.ghost_amount}</span></div>
        `;
    }

    html += `<div class="explanation">${anomaly.explanation}</div>`;
    content.innerHTML = html;
    document.getElementById("modal-overlay").classList.remove("hidden");
}

// ---------------------------------------------------------------------------
// API Calls
// ---------------------------------------------------------------------------
async function analyzeTransactions(transactions, vehicleClass) {
    setStatus("loading", "🔍 Analyzing transactions against 40+ toll plazas...");

    try {
        const response = await fetch(`${API_BASE}/analyze`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ transactions, vehicleClass }),
        });

        if (!response.ok) throw new Error(`API returned ${response.status}`);
        const data = await response.json();

        setStatus("success", `✅ Analysis complete. Found ${data.summary.total_anomalies} ghost toll(s).`);
        renderResults(data);
    } catch (err) {
        console.error("Analysis error:", err);
        setStatus("error", `❌ Analysis failed: ${err.message}. Check that your API URL is configured in app.js.`);
    }
}

async function ocrImage(base64Image) {
    setStatus("loading", "📸 Running AWS Textract OCR on your statement...");

    try {
        const response = await fetch(`${API_BASE}/ocr`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ image: base64Image }),
        });

        if (!response.ok) throw new Error(`OCR API returned ${response.status}`);
        const data = await response.json();

        if (data.transactions && data.transactions.length > 0) {
            setStatus("success", `📄 Extracted ${data.transactions.length} transactions. Running analysis...`);
            const vehicleClass = document.getElementById("vehicle-class").value;
            await analyzeTransactions(data.transactions, vehicleClass);
        } else {
            setStatus("error", "No toll transactions found in the image. Try uploading a clearer screenshot.");
        }
    } catch (err) {
        setStatus("error", `❌ OCR failed: ${err.message}`);
    }
}

// ---------------------------------------------------------------------------
// File Parsing
// ---------------------------------------------------------------------------
function parseCSV(text) {
    const lines = text.trim().split("\n");
    if (lines.length < 2) return [];

    const headers = lines[0].split(",").map(h => h.trim().toLowerCase());
    const transactions = [];

    for (let i = 1; i < lines.length; i++) {
        const values = lines[i].split(",").map(v => v.trim());
        if (values.length < headers.length) continue;

        const obj = {};
        headers.forEach((h, idx) => { obj[h] = values[idx]; });

        transactions.push({
            plazaName: obj.plazaname || obj.plaza_name || obj.plaza || obj.toll || obj.tollname || "",
            amount: parseFloat(obj.amount || obj.amt || obj.debit || "0"),
            timestamp: obj.timestamp || obj.date || obj.datetime || obj.time || "",
            transaction_id: obj.transaction_id || obj.txn_id || obj.id || `TXN_${i}`,
        });
    }
    return transactions;
}

function parseJSON(text) {
    try {
        const data = JSON.parse(text);
        const arr = Array.isArray(data) ? data : (data.transactions || []);
        return arr.map(t => ({
            plazaName: t.plazaName || t.plaza_name || t.plaza || "",
            amount: parseFloat(t.amount || 0),
            timestamp: t.timestamp || t.date || "",
            transaction_id: t.transaction_id || t.transactionId || "",
        }));
    } catch (e) {
        return [];
    }
}

// ---------------------------------------------------------------------------
// Status Helper
// ---------------------------------------------------------------------------
function setStatus(type, message) {
    const el = document.getElementById("upload-status");
    el.className = `status ${type}`;
    el.textContent = message;
    el.classList.remove("hidden");
    if (type === "loading") el.classList.add("loading-pulse");
    else el.classList.remove("loading-pulse");
}

// ---------------------------------------------------------------------------
// Dispute Packet Generator
// ---------------------------------------------------------------------------
function generateDisputePacket() {
    if (!currentResults) return;
    const { summary, anomalies } = currentResults;

    let text = "=" .repeat(60) + "\n";
    text += "GHOST TOLL — DISPUTE PACKET\n";
    text += "Generated: " + new Date().toISOString() + "\n";
    text += "=" .repeat(60) + "\n\n";
    text += `Vehicle Class: ${summary.vehicle_class}\n`;
    text += `Total Transactions Analyzed: ${summary.total_transactions}\n`;
    text += `Ghost Tolls Found: ${summary.total_anomalies}\n`;
    text += `Total Amount Disputed: ₹${summary.total_ghost_amount}\n\n`;
    text += "-".repeat(60) + "\n";
    text += "ANOMALY DETAILS\n";
    text += "-".repeat(60) + "\n\n";

    anomalies.forEach((a, i) => {
        text += `[${i + 1}] ${a.type.replace(/_/g, " ")}\n`;
        text += `    ${a.explanation}\n`;
        text += `    Ghost Amount: ₹${a.ghost_amount}\n\n`;
    });

    text += "-".repeat(60) + "\n";
    text += "HOW TO FILE A DISPUTE\n";
    text += "-".repeat(60) + "\n";
    text += "1. Call NHAI Helpline: 1033\n";
    text += "2. Email: falsededuction@ihmcl.com\n";
    text += "3. Use Rajmargyatra App to log grievance\n";
    text += "4. Contact your Fastag issuing bank for chargeback\n";
    text += "5. If unresolved in 30 days, file at edakhil.nic.in (Consumer Court)\n\n";
    text += "Attach this document along with your Fastag statement.\n";

    // Download as text file
    const blob = new Blob([text], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `ghost-toll-dispute-${Date.now()}.txt`;
    link.click();
    URL.revokeObjectURL(url);
}

// ---------------------------------------------------------------------------
// Event Listeners
// ---------------------------------------------------------------------------
document.addEventListener("DOMContentLoaded", () => {
    initMap();

    // Load Demo Data
    document.getElementById("btn-demo-data").addEventListener("click", async () => {
        setStatus("loading", "⚡ Loading demo data (37 transactions across 5 months)...");
        try {
            // Try to fetch the sample data file
            let transactions;
            try {
                const resp = await fetch("sample_transactions.json");
                transactions = await resp.json();
            } catch (e) {
                // Fallback: fetch from same origin or use hardcoded
                const resp = await fetch("../data/sample_transactions.json");
                transactions = await resp.json();
            }
            const vehicleClass = document.getElementById("vehicle-class").value;
            await analyzeTransactions(transactions, vehicleClass);
        } catch (err) {
            // Hardcoded fallback demo data
            const demoData = [
                {"plazaName":"Kherki Daula","amount":155,"timestamp":"2026-09-05T14:32:00"},
                {"plazaName":"Krishnagiri","amount":110,"timestamp":"2026-09-05T14:37:00"},
                {"plazaName":"Shahjahanpur","amount":125,"timestamp":"2026-09-10T09:14:22"},
                {"plazaName":"Shahjahanpur","amount":125,"timestamp":"2026-09-10T09:14:28"},
                {"plazaName":"Kherki Daula","amount":530,"timestamp":"2026-09-25T08:00:00"},
                {"plazaName":"Kundli","amount":95,"timestamp":"2026-10-05T06:30:00"},
                {"plazaName":"Gharaunda","amount":85,"timestamp":"2026-10-05T08:00:00"},
                {"plazaName":"Gharaunda","amount":85,"timestamp":"2026-10-05T08:00:04"},
                {"plazaName":"Bhubaneswar","amount":110,"timestamp":"2026-10-12T11:30:00"},
                {"plazaName":"Kherki Daula","amount":155,"timestamp":"2026-10-20T09:00:00"},
                {"plazaName":"Shahjahanpur","amount":125,"timestamp":"2026-10-20T12:00:00"},
                {"plazaName":"Shahjahanpur","amount":125,"timestamp":"2026-10-20T18:00:00"},
                {"plazaName":"Kherki Daula","amount":155,"timestamp":"2026-10-20T21:00:00"},
                {"plazaName":"Shahjahanpur","amount":125,"timestamp":"2026-11-10T11:30:00"},
                {"plazaName":"Jaipur Ajmer Road","amount":110,"timestamp":"2026-11-10T13:00:00"},
                {"plazaName":"Udaipur","amount":105,"timestamp":"2026-11-10T17:00:00"},
                {"plazaName":"Ahmedabad","amount":130,"timestamp":"2026-11-11T09:00:00"},
            ];
            const vehicleClass = document.getElementById("vehicle-class").value;
            await analyzeTransactions(demoData, vehicleClass);
        }
    });

    // CSV/JSON Upload
    document.getElementById("csv-upload").addEventListener("change", async (e) => {
        const file = e.target.files[0];
        if (!file) return;

        const text = await file.text();
        let transactions;

        if (file.name.endsWith(".json")) {
            transactions = parseJSON(text);
        } else {
            transactions = parseCSV(text);
        }

        if (transactions.length === 0) {
            setStatus("error", "No transactions found in file. Check format.");
            return;
        }

        setStatus("success", `📄 Parsed ${transactions.length} transactions from ${file.name}`);
        const vehicleClass = document.getElementById("vehicle-class").value;
        await analyzeTransactions(transactions, vehicleClass);
    });

    // Image Upload (Textract OCR)
    document.getElementById("img-upload").addEventListener("change", (e) => {
        const file = e.target.files[0];
        if (!file) return;

        const reader = new FileReader();
        reader.onload = async (evt) => {
            const base64 = evt.target.result;
            await ocrImage(base64);
        };
        reader.readAsDataURL(file);
    });

    // Modal close
    document.getElementById("modal-close").addEventListener("click", () => {
        document.getElementById("modal-overlay").classList.add("hidden");
    });
    document.getElementById("modal-overlay").addEventListener("click", (e) => {
        if (e.target === e.currentTarget) {
            document.getElementById("modal-overlay").classList.add("hidden");
        }
    });

    // Dispute packet
    document.getElementById("btn-dispute").addEventListener("click", generateDisputePacket);
});
