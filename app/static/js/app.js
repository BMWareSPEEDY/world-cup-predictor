document.addEventListener("DOMContentLoaded", async () => {
    const teamASelect = document.getElementById("teamASelect");
    const teamBSelect = document.getElementById("teamBSelect");
    const modeToggle = document.getElementById("modeToggle");
    const modeLabel = document.getElementById("modeLabel");
    
    let squads = {}; // Global store for squads
    let bttsPredicted = false;
    let winnerPredicted = null;
    let currentAnalysisId = 0;
    let currentVenueWeather = null;
    let currentFormA = null;
    let currentFormB = null;
    let currentPredictedScoresPopularity = [];
    let currentH2HData = null;
    let currentBookmakerOdds = null;

    // Bind sliders
    const binds = ["teamAMorale", "teamAAtk", "teamADef", "teamBMorale", "teamBAtk", "teamBDef"];
    binds.forEach(id => {
        const slider = document.getElementById(id);
        const valSpan = document.getElementById(id + "Val");
        if (slider && valSpan) {
            slider.addEventListener("input", e => valSpan.textContent = parseFloat(e.target.value).toFixed(1));
        }
    });

    // Recalculate and display ratings based on active players
    function recalculateRatings(teamName, ratingsPrefix) {
        const players = squads[teamName] || [];
        const activePlayers = players.filter(p => !p.injured);
        
        const forwards = activePlayers.filter(p => p.group === 'Attack');
        const midfielders = activePlayers.filter(p => p.group === 'Midfield');
        const defenders = activePlayers.filter(p => p.group === 'Defense');
        const gks = activePlayers.filter(p => p.group === 'GK');
        
        // Sort descending by overall rating
        forwards.sort((a, b) => b.overall - a.overall);
        midfielders.sort((a, b) => b.overall - a.overall);
        defenders.sort((a, b) => b.overall - a.overall);
        gks.sort((a, b) => b.overall - a.overall);
        
        // Calculations match backend data logic
        const atkRating = forwards.length > 0 
            ? forwards.slice(0, 3).reduce((sum, p) => sum + p.overall, 0) / Math.min(3, forwards.length)
            : 70.0;
            
        const midRating = midfielders.length > 0
            ? midfielders.slice(0, 4).reduce((sum, p) => sum + p.overall, 0) / Math.min(4, midfielders.length)
            : 70.0;
            
        const defRating = defenders.length > 0
            ? defenders.slice(0, 4).reduce((sum, p) => sum + p.overall, 0) / Math.min(4, defenders.length)
            : 70.0;
            
        const gkRating = gks.length > 0
            ? Math.max(...gks.map(p => p.overall))
            : 70.0;

        // Speed: pace of top 3 forwards and top 4 midfielders
        const speedPlayers = forwards.slice(0, 3).concat(midfielders.slice(0, 4));
        const speedRating = speedPlayers.length > 0
            ? speedPlayers.reduce((sum, p) => sum + p.stats.pace, 0) / speedPlayers.length
            : 70.0;

        // Passing: passing of top 4 midfielders and top 4 defenders
        const passingPlayers = midfielders.slice(0, 4).concat(defenders.slice(0, 4));
        const passingRating = passingPlayers.length > 0
            ? passingPlayers.reduce((sum, p) => sum + p.stats.passing, 0) / passingPlayers.length
            : 70.0;

        // GK Save: diving and reflexes of top goalkeeper
        const gkSaveRating = gks.length > 0
            ? (gks[0].stats.gk_diving + gks[0].stats.gk_reflexes) / 2.0
            : 70.0;

        // Overall: average of the top 11 active players
        const sortedActive = [...activePlayers].sort((a, b) => b.overall - a.overall);
        const overallRating = sortedActive.length > 0
            ? sortedActive.slice(0, 11).reduce((sum, p) => sum + p.overall, 0) / Math.min(11, sortedActive.length)
            : 70.0;
            
        document.getElementById(`${ratingsPrefix}OverallRating`).textContent = overallRating.toFixed(1);
        document.getElementById(`${ratingsPrefix}AtkRating`).textContent = atkRating.toFixed(1);
        document.getElementById(`${ratingsPrefix}MidRating`).textContent = midRating.toFixed(1);
        document.getElementById(`${ratingsPrefix}DefRating`).textContent = defRating.toFixed(1);
        document.getElementById(`${ratingsPrefix}GkRating`).textContent = gkRating.toFixed(0);
        document.getElementById(`${ratingsPrefix}SpdRating`).textContent = speedRating.toFixed(1);
        document.getElementById(`${ratingsPrefix}PasRating`).textContent = passingRating.toFixed(1);
        document.getElementById(`${ratingsPrefix}GksRating`).textContent = gkSaveRating.toFixed(0);
    }

    // Render venue and weather badge
    function renderVenueWeatherBadge(venueWeather) {
        const vwBadge = document.getElementById("resVenueWeather");
        if (vwBadge && venueWeather) {
            const venueText = document.getElementById("resVenueText");
            const weatherText = document.getElementById("resWeatherText");
            const weatherIconSpan = vwBadge.querySelector(".weather-icon");
            
            // Get weather conditions icon
            let weatherIcon = "☀️";
            const cond = venueWeather.condition ? venueWeather.condition.toLowerCase() : "";
            if (cond.includes("rain") || cond.includes("wet")) {
                weatherIcon = "🌧️";
            } else if (cond.includes("cloud") || cond.includes("overcast")) {
                weatherIcon = "☁️";
            } else if (cond.includes("indoor") || cond.includes("roof")) {
                weatherIcon = "🏟️";
            }
            
            if (weatherIconSpan) {
                weatherIconSpan.textContent = weatherIcon;
            }
            
            venueText.textContent = `${venueWeather.stadium} (${venueWeather.city})`;
            weatherText.textContent = `${venueWeather.temp}°C ${venueWeather.condition} (Altitude: ${venueWeather.altitude}m)`;
            
            vwBadge.classList.remove("hidden");
        } else if (vwBadge) {
            vwBadge.classList.add("hidden");
        }
    }

    // Render roster table
    function renderSquad(teamName, containerId, ratingsPrefix) {
        const players = squads[teamName] || [];
        const tbody = document.getElementById(containerId);
        tbody.innerHTML = "";
        
        players.forEach(player => {
            const tr = document.createElement("tr");
            tr.className = "player-row";
            if (player.injured) {
                tr.classList.add("injured");
            }
            
            tr.innerHTML = `
                <td>
                    <div style="font-weight: 600; font-size: 0.95rem;">${player.name}</div>
                    <div style="font-size: 0.75rem; color: var(--text-muted);">${player.long_name}</div>
                </td>
                <td><span style="background: rgba(255,255,255,0.08); padding: 0.2rem 0.4rem; border-radius: 4px; font-size: 0.75rem; font-weight: bold;">${player.position}</span></td>
                <td style="font-weight: 600; color: var(--primary);">${player.overall}</td>
                <td style="text-align: center;">
                    <label class="switch">
                        <input type="checkbox" class="player-toggle" ${player.injured ? "" : "checked"}>
                        <span class="slider"></span>
                    </label>
                </td>
            `;
            
            const checkbox = tr.querySelector(".player-toggle");
            checkbox.addEventListener("change", (e) => {
                player.injured = !e.target.checked;
                if (player.injured) {
                    tr.classList.add("injured");
                } else {
                    tr.classList.remove("injured");
                }
                recalculateRatings(teamName, ratingsPrefix);
            });
            
            tbody.appendChild(tr);
        });
        
        recalculateRatings(teamName, ratingsPrefix);
    }

    // Fetch and render upcoming fixtures
    async function loadFixtures() {
        try {
            const res = await fetch("/api/fixtures");
            const fixtures = await res.json();
            const container = document.getElementById("fixturesList");
            container.innerHTML = "";
            
            fixtures.forEach(f => {
                const card = document.createElement("div");
                card.className = "fixture-card";
                card.innerHTML = `
                    <div class="fixture-date">${f.date}</div>
                    <div class="fixture-matchup">${f.team_a} vs ${f.team_b}</div>
                    <div class="fixture-details">${f.stage} | ${f.stadium}</div>
                `;
                card.addEventListener("click", () => {
                    teamASelect.value = f.team_a;
                    teamBSelect.value = f.team_b;
                    
                    // Reset injury states on load to make scan clean
                    (squads[f.team_a] || []).forEach(p => p.injured = false);
                    (squads[f.team_b] || []).forEach(p => p.injured = false);
                    
                    bttsPredicted = false;
                    winnerPredicted = null;
                    currentVenueWeather = null;
                    currentFormA = null;
                    currentFormB = null;
                    currentPredictedScoresPopularity = [];
                    currentH2HData = null;
                    currentBookmakerOdds = null;
                    
                    const vwBadge = document.getElementById("resVenueWeather");
                    if (vwBadge) vwBadge.classList.add("hidden");
                    
                    const webContainer = document.getElementById("webPredictionsInsights");
                    if (webContainer) webContainer.classList.add("hidden");
                    
                    updateSelectedLineups();
                    
                    if (modeToggle.checked) {
                        runAIAnalysis();
                    } else {
                        triggerPrediction();
                    }
                });
                container.appendChild(card);
            });
        } catch (e) {
            console.error("Failed to load fixtures", e);
            document.getElementById("fixturesList").innerHTML = "<div class='loading-text' style='color: var(--accent);'>Failed to load fixtures.</div>";
        }
    }

    // Run AI web search for news and injuries
    async function runAIAnalysis() {
        currentAnalysisId++;
        const analysisId = currentAnalysisId;

        const teamA = teamASelect.value;
        const teamB = teamBSelect.value;
        
        const webContainer = document.getElementById("webPredictionsInsights");
        if (webContainer) webContainer.classList.add("hidden");
        
        const predictBtn = document.getElementById("predictBtn");
        predictBtn.textContent = "AI Scanning Web...";
        predictBtn.disabled = true;
        
        const contextA = document.getElementById("contextA");
        const contextB = document.getElementById("contextB");
        const resScore = document.getElementById("resScore");
        const resTeamA = document.getElementById("resTeamA");
        const resTeamB = document.getElementById("resTeamB");
        const probA = document.getElementById("probA");
        const probDraw = document.getElementById("probDraw");
        const probB = document.getElementById("probB");
        
        // Show results section and scroll
        document.getElementById("resultsSection").classList.remove("hidden");
        document.getElementById("resultsSection").scrollIntoView({behavior: "smooth"});
        
        // Activate premium skeleton loading pulse
        contextA.classList.add("loading-pulse");
        contextB.classList.add("loading-pulse");
        resScore.classList.add("loading-pulse");
        resTeamA.classList.add("loading-pulse");
        resTeamB.classList.add("loading-pulse");
        probA.classList.add("loading-pulse");
        probDraw.classList.add("loading-pulse");
        probB.classList.add("loading-pulse");
        const pFirstA = document.getElementById("probFirstA");
        const pNoGoal = document.getElementById("probNoGoal");
        const pFirstB = document.getElementById("probFirstB");
        if (pFirstA) pFirstA.classList.add("loading-pulse");
        if (pNoGoal) pNoGoal.classList.add("loading-pulse");
        if (pFirstB) pFirstB.classList.add("loading-pulse");

        
        contextA.innerHTML = "Searching the web for latest injury news & tactical updates...";
        contextB.innerHTML = "Searching the web for latest injury news & tactical updates...";
        resScore.innerHTML = "&nbsp;";
        resTeamA.innerHTML = "&nbsp;";
        resTeamB.innerHTML = "&nbsp;";

        try {
            const rosterA = squads[teamA] || [];
            const rosterB = squads[teamB] || [];
            
            const res = await fetch("/api/match-context", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    team_a: teamA,
                    team_b: teamB,
                    roster_a: rosterA,
                    roster_b: rosterB
                })
            });
            const analysis = await res.json();

            if (analysisId !== currentAnalysisId) return;
            
            // Apply injuries for Team A
            rosterA.forEach(p => {
                const isInjured = analysis.team_a_injured.some(name => 
                    p.name.toLowerCase().includes(name.toLowerCase()) || 
                    p.long_name.toLowerCase().includes(name.toLowerCase()) ||
                    name.toLowerCase().includes(p.name.toLowerCase())
                );
                p.injured = isInjured;
            });
            
            // Apply injuries for Team B
            rosterB.forEach(p => {
                const isInjured = analysis.team_b_injured.some(name => 
                    p.name.toLowerCase().includes(name.toLowerCase()) || 
                    p.long_name.toLowerCase().includes(name.toLowerCase()) ||
                    name.toLowerCase().includes(p.name.toLowerCase())
                );
                p.injured = isInjured;
            });
            
            // Re-render squad lists
            renderSquad(teamA, "teamAPlayerList", "teamA");
            renderSquad(teamB, "teamBPlayerList", "teamB");
            
            // Set AI-calculated morale & modifiers
            const moraleA = analysis.team_a_morale || 1.0;
            const moraleB = analysis.team_b_morale || 1.0;
            const atkA = analysis.team_a_atk_mod || 1.0;
            const defA = analysis.team_a_def_mod || 1.0;
            const atkB = analysis.team_b_atk_mod || 1.0;
            const defB = analysis.team_b_def_mod || 1.0;
            
            bttsPredicted = analysis.btts_predicted || false;
            winnerPredicted = analysis.winner_predicted || null;
            
            document.getElementById("teamAMorale").value = moraleA;
            document.getElementById("teamAMoraleVal").textContent = parseFloat(moraleA).toFixed(1);
            document.getElementById("teamBMorale").value = moraleB;
            document.getElementById("teamBMoraleVal").textContent = parseFloat(moraleB).toFixed(1);
            
            document.getElementById("teamAAtk").value = atkA;
            document.getElementById("teamAAtkVal").textContent = parseFloat(atkA).toFixed(1);
            document.getElementById("teamADef").value = defA;
            document.getElementById("teamADefVal").textContent = parseFloat(defA).toFixed(1);
            
            document.getElementById("teamBAtk").value = atkB;
            document.getElementById("teamBAtkVal").textContent = parseFloat(atkB).toFixed(1);
            document.getElementById("teamBDef").value = defB;
            document.getElementById("teamBDefVal").textContent = parseFloat(defB).toFixed(1);
            
            // Update context boxes
            contextA.textContent = analysis.team_a_context;
            contextB.textContent = analysis.team_b_context;
            
            // Extract venue weather, form and popularity
            currentVenueWeather = analysis.venue_weather || null;
            currentFormA = analysis.form_a || null;
            currentFormB = analysis.form_b || null;
            currentPredictedScoresPopularity = analysis.predicted_scores_popularity || [];
            currentH2HData = analysis.h2h_data || null;
            currentBookmakerOdds = analysis.bookmaker_odds || null;
            
            renderVenueWeatherBadge(currentVenueWeather);
            
            // Render popular score predictions from the web
            const webGrid = document.getElementById("webScoresGrid");
            const webContainer = document.getElementById("webPredictionsInsights");
            if (webGrid && webContainer) {
                webGrid.innerHTML = "";
                const popularity = analysis.predicted_scores_popularity || [];
                if (popularity.length > 0) {
                    webContainer.classList.remove("hidden");
                    popularity.forEach(item => {
                        const card = document.createElement("div");
                        card.className = "web-score-card";
                        card.innerHTML = `
                            <div class="score">${item.home} - ${item.away}</div>
                            <div class="count-pill">${item.count} ${item.count === 1 ? 'tip' : 'tips'}</div>
                        `;
                        webGrid.appendChild(card);
                    });
                } else {
                    webContainer.classList.add("hidden");
                }
            }
            
            // Remove skeleton pulse
            contextA.classList.remove("loading-pulse");
            contextB.classList.remove("loading-pulse");
            resScore.classList.remove("loading-pulse");
            resTeamA.classList.remove("loading-pulse");
            resTeamB.classList.remove("loading-pulse");
            probA.classList.remove("loading-pulse");
            probDraw.classList.remove("loading-pulse");
            probB.classList.remove("loading-pulse");
            const pFirstA = document.getElementById("probFirstA");
            const pNoGoal = document.getElementById("probNoGoal");
            const pFirstB = document.getElementById("probFirstB");
            if (pFirstA) pFirstA.classList.remove("loading-pulse");
            if (pNoGoal) pNoGoal.classList.remove("loading-pulse");
            if (pFirstB) pFirstB.classList.remove("loading-pulse");
            
            // Fire prediction immediately
            await triggerPrediction();

        } catch (e) {
            if (analysisId !== currentAnalysisId) return;
            console.error("AI Analysis failed", e);
            contextA.classList.remove("loading-pulse");
            contextB.classList.remove("loading-pulse");
            resScore.classList.remove("loading-pulse");
            resTeamA.classList.remove("loading-pulse");
            resTeamB.classList.remove("loading-pulse");
            probA.classList.remove("loading-pulse");
            probDraw.classList.remove("loading-pulse");
            probB.classList.remove("loading-pulse");
            const pFirstA = document.getElementById("probFirstA");
            const pNoGoal = document.getElementById("probNoGoal");
            const pFirstB = document.getElementById("probFirstB");
            if (pFirstA) pFirstA.classList.remove("loading-pulse");
            if (pNoGoal) pNoGoal.classList.remove("loading-pulse");
            if (pFirstB) pFirstB.classList.remove("loading-pulse");

            
            currentVenueWeather = null;
            currentFormA = null;
            currentFormB = null;
            currentPredictedScoresPopularity = [];
            currentH2HData = null;
            currentBookmakerOdds = null;
            renderVenueWeatherBadge(null);

            const webContainer = document.getElementById("webPredictionsInsights");
            if (webContainer) webContainer.classList.add("hidden");

            contextA.textContent = "AI scan failed. Using base player statistics.";
            contextB.textContent = "AI scan failed. Using base player statistics.";
            await triggerPrediction();
        } finally {
            if (analysisId === currentAnalysisId) {
                predictBtn.textContent = "Predict Outcome";
                predictBtn.disabled = false;
            }
        }
    }

    // Trigger score prediction
    async function triggerPrediction() {
        if (!modeToggle.checked) {
            const webContainer = document.getElementById("webPredictionsInsights");
            if (webContainer) webContainer.classList.add("hidden");
        }
        
        const payload = {
            team_a: teamASelect.value,
            team_b: teamBSelect.value,
            team_a_overrides: {
                morale: parseFloat(document.getElementById("teamAMorale").value),
                overall: parseFloat(document.getElementById("teamAOverallRating").textContent),
                attack: parseFloat(document.getElementById("teamAAtkRating").textContent),
                midfield: parseFloat(document.getElementById("teamAMidRating").textContent),
                defense: parseFloat(document.getElementById("teamADefRating").textContent),
                goalkeeping: parseFloat(document.getElementById("teamAGkRating").textContent),
                speed: parseFloat(document.getElementById("teamASpdRating").textContent),
                passing: parseFloat(document.getElementById("teamAPasRating").textContent),
                gk_save: parseFloat(document.getElementById("teamAGksRating").textContent),
                injuries_atk: parseFloat(document.getElementById("teamAAtk").value),
                injuries_def: parseFloat(document.getElementById("teamADef").value),
                btts_predicted: bttsPredicted,
                winner_predicted: winnerPredicted
            },
            team_b_overrides: {
                morale: parseFloat(document.getElementById("teamBMorale").value),
                overall: parseFloat(document.getElementById("teamBOverallRating").textContent),
                attack: parseFloat(document.getElementById("teamBAtkRating").textContent),
                midfield: parseFloat(document.getElementById("teamBMidRating").textContent),
                defense: parseFloat(document.getElementById("teamBDefRating").textContent),
                goalkeeping: parseFloat(document.getElementById("teamBGkRating").textContent),
                speed: parseFloat(document.getElementById("teamBSpdRating").textContent),
                passing: parseFloat(document.getElementById("teamBPasRating").textContent),
                gk_save: parseFloat(document.getElementById("teamBGksRating").textContent),
                injuries_atk: parseFloat(document.getElementById("teamBAtk").value),
                injuries_def: parseFloat(document.getElementById("teamBDef").value)
            },
            venue_weather: currentVenueWeather,
            form_a: currentFormA,
            form_b: currentFormB,
            predicted_scores_popularity: currentPredictedScoresPopularity,
            h2h_data: currentH2HData,
            bookmaker_odds: currentBookmakerOdds
        };

        const res = await fetch("/api/predict", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        const data = await res.json();
        
        document.getElementById("resultsSection").classList.remove("hidden");
        
        document.getElementById("resTeamA").textContent = data.team_a.substring(0,3).toUpperCase();
        document.getElementById("resTeamB").textContent = data.team_b.substring(0,3).toUpperCase();
        document.getElementById("resScore").textContent = data.most_likely_score;
        
        // Render venue/weather badge
        renderVenueWeatherBadge(data.venue_weather || currentVenueWeather);

        
        document.getElementById("probA").style.width = (data.prob_a_win * 100) + "%";
        document.getElementById("probAText").textContent = (data.prob_a_win * 100).toFixed(1) + "%";
        
        document.getElementById("probDraw").style.width = (data.prob_draw * 100) + "%";
        document.getElementById("probDrawText").textContent = (data.prob_draw * 100).toFixed(1) + "%";
        
        document.getElementById("probB").style.width = (data.prob_b_win * 100) + "%";
        document.getElementById("probBText").textContent = (data.prob_b_win * 100).toFixed(1) + "%";
        
        // Render first goal probabilities
        const firstGoalTeamATitle = document.getElementById("firstGoalTeamATitle");
        const firstGoalTeamBTitle = document.getElementById("firstGoalTeamBTitle");
        if (firstGoalTeamATitle) firstGoalTeamATitle.textContent = `${data.team_a} Scores First`;
        if (firstGoalTeamBTitle) firstGoalTeamBTitle.textContent = `${data.team_b} Scores First`;
        
        const pfA = data.prob_a_first_goal || 0.0;
        const pfNo = data.prob_no_goal || 0.0;
        const pfB = data.prob_b_first_goal || 0.0;
        
        const pFirstA = document.getElementById("probFirstA");
        const pFirstAText = document.getElementById("probFirstAText");
        const pNoGoal = document.getElementById("probNoGoal");
        const pNoGoalText = document.getElementById("probNoGoalText");
        const pFirstB = document.getElementById("probFirstB");
        const pFirstBText = document.getElementById("probFirstBText");
        
        if (pFirstA) pFirstA.style.width = (pfA * 100) + "%";
        if (pFirstAText) pFirstAText.textContent = (pfA * 100).toFixed(1) + "%";
        
        if (pNoGoal) pNoGoal.style.width = (pfNo * 100) + "%";
        if (pNoGoalText) pNoGoalText.textContent = (pfNo * 100).toFixed(1) + "%";
        
        if (pFirstB) pFirstB.style.width = (pfB * 100) + "%";
        if (pFirstBText) pFirstBText.textContent = (pfB * 100).toFixed(1) + "%";
    }

    // Handle UI disabling based on AI mode
    function updateModeUI() {
        const isAI = modeToggle.checked;
        modeLabel.textContent = isAI ? "AI Auto-Analyze" : "Manual Simulator";
        
        const modifiers = document.querySelectorAll(".modifiers");
        modifiers.forEach(div => {
            if (isAI) {
                div.classList.add("disabled");
            } else {
                div.classList.remove("disabled");
            }
        });
        
        const tables = document.querySelectorAll(".player-table");
        tables.forEach(tbl => {
            if (isAI) {
                tbl.classList.add("disabled");
            } else {
                tbl.classList.remove("disabled");
            }
        });
    }

    // Load initial data
    try {
        // Fetch squads first
        const squadsRes = await fetch("/api/squads");
        squads = await squadsRes.json();
        
        // Fetch teams
        const res = await fetch("/api/teams");
        const teams = await res.json();
        
        teams.forEach(t => {
            let optA = new Option(t.name, t.name);
            let optB = new Option(t.name, t.name);
            teamASelect.add(optA);
            teamBSelect.add(optB);
        });
        
        if (teams.length > 1) {
            teamBSelect.selectedIndex = 1;
        }

        updateSelectedLineups();
        updateModeUI();
        await loadFixtures();

    } catch (e) {
        console.error("Failed to load startup data", e);
    }

    function updateSelectedLineups() {
        const teamA = teamASelect.value;
        const teamB = teamBSelect.value;
        
        document.getElementById("squadTeamATitle").textContent = teamA;
        document.getElementById("squadTeamBTitle").textContent = teamB;
        
        renderSquad(teamA, "teamAPlayerList", "teamA");
        renderSquad(teamB, "teamBPlayerList", "teamB");
    }

    // Dropdown listeners
    teamASelect.addEventListener("change", () => {
        (squads[teamASelect.value] || []).forEach(p => p.injured = false);
        bttsPredicted = false;
        winnerPredicted = null;
        currentVenueWeather = null;
        currentFormA = null;
        currentFormB = null;
        currentPredictedScoresPopularity = [];
        currentH2HData = null;
        currentBookmakerOdds = null;
        renderVenueWeatherBadge(null);
        const webContainer = document.getElementById("webPredictionsInsights");
        if (webContainer) webContainer.classList.add("hidden");
        updateSelectedLineups();
        if (modeToggle.checked) {
            runAIAnalysis();
        }
    });
    
    teamBSelect.addEventListener("change", () => {
        (squads[teamBSelect.value] || []).forEach(p => p.injured = false);
        bttsPredicted = false;
        winnerPredicted = null;
        currentVenueWeather = null;
        currentFormA = null;
        currentFormB = null;
        currentPredictedScoresPopularity = [];
        currentH2HData = null;
        currentBookmakerOdds = null;
        renderVenueWeatherBadge(null);
        const webContainer = document.getElementById("webPredictionsInsights");
        if (webContainer) webContainer.classList.add("hidden");
        updateSelectedLineups();
        if (modeToggle.checked) {
            runAIAnalysis();
        }
    });

    modeToggle.addEventListener("change", () => {
        bttsPredicted = false;
        winnerPredicted = null;
        currentVenueWeather = null;
        currentFormA = null;
        currentFormB = null;
        currentPredictedScoresPopularity = [];
        currentH2HData = null;
        currentBookmakerOdds = null;
        renderVenueWeatherBadge(null);
        updateModeUI();
        const webContainer = document.getElementById("webPredictionsInsights");
        if (webContainer) webContainer.classList.add("hidden");
        if (modeToggle.checked) {
            runAIAnalysis();
        }
    });

    async function refreshSquad(teamName, buttonId, containerId, ratingsPrefix) {
        const btn = document.getElementById(buttonId);
        if (!btn) return;
        
        btn.classList.add("loading");
        btn.disabled = true;
        
        const isTeamA = ratingsPrefix === "teamA";
        const overlay = document.getElementById(isTeamA ? "teamALoadingOverlay" : "teamBLoadingOverlay");
        const table = document.getElementById(isTeamA ? "teamAPlayerTable" : "teamBPlayerTable");
        
        if (overlay) overlay.classList.remove("hidden");
        if (table) table.classList.add("loading-blur");
        
        try {
            const res = await fetch("/api/squad/refresh", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ team: teamName })
            });
            
            if (!res.ok) {
                const err = await res.json();
                throw new Error(err.detail || "Failed to refresh squad");
            }
            
            const data = await res.json();
            squads[teamName] = data.squad;
            
            // Re-render
            renderSquad(teamName, containerId, ratingsPrefix);
            
            // Re-run analysis or prediction to update UI instantly
            if (modeToggle.checked) {
                await runAIAnalysis();
            } else {
                await triggerPrediction();
            }
            
        } catch (e) {
            console.error("Squad refresh failed", e);
            alert("Failed to refresh squad from Wikipedia: " + e.message);
        } finally {
            btn.classList.remove("loading");
            btn.disabled = false;
            if (overlay) overlay.classList.add("hidden");
            if (table) table.classList.remove("loading-blur");
        }
    }

    document.getElementById("refreshTeamABtn").addEventListener("click", () => {
        refreshSquad(teamASelect.value, "refreshTeamABtn", "teamAPlayerList", "teamA");
    });
    
    document.getElementById("refreshTeamBBtn").addEventListener("click", () => {
        refreshSquad(teamBSelect.value, "refreshTeamBBtn", "teamBPlayerList", "teamB");
    });

    // Manual Predict Trigger Click
    document.getElementById("predictBtn").addEventListener("click", async () => {
        const btn = document.getElementById("predictBtn");
        btn.textContent = "Simulating...";
        btn.disabled = true;
        try {
            if (modeToggle.checked) {
                await runAIAnalysis();
            } else {
                await triggerPrediction();
            }
        } catch(e) {
            alert("Error predicting match.");
        } finally {
            btn.textContent = "Predict Outcome";
            btn.disabled = false;
        }
    });
});
