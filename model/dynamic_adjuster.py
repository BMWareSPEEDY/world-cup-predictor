import os
import google.generativeai as genai
import json
import datetime
import unicodedata
import requests
import re
import html as html_lib

def normalize_text(text):
    text = unicodedata.normalize('NFKD', text)
    return "".join([c for c in text if not unicodedata.combining(c)]).lower()

def player_matches_text(p, norm_text, squad_players):
    # Get common name words from short name (e.g., "L. Messi" -> ["messi"])
    short_words = normalize_text(p.get('name', '')).split()
    clean_short_words = [w for w in short_words if not w.endswith('.')]
    if not clean_short_words:
        return False
        
    # Common name is the last word of clean short words (e.g., "messi" or "martinez" or "maria")
    common_surname = clean_short_words[-1]
    
    # Check for collision in the squad for the common surname
    has_collision = False
    for other in squad_players:
        if other.get('sofifa_id') != p.get('sofifa_id'):
            other_short = normalize_text(other.get('name', '')).split()
            other_clean = [w for w in other_short if not w.endswith('.')]
            if other_clean and other_clean[-1] == common_surname:
                has_collision = True
                break
                
    # If no collision and common surname is in text
    if not has_collision:
        # Check if the entire clean short name is in the text (e.g., "di maria" in text)
        full_short = " ".join(clean_short_words)
        if full_short in norm_text:
            return True
        # Or if the common surname is in the text
        if len(common_surname) >= 3 and common_surname in norm_text:
            return True
            
    # If there is a collision, require a second identifier
    if common_surname in norm_text:
        # Check other words in long name (e.g. first/middle names)
        long_words = normalize_text(p.get('long_name', '')).split()
        for w in long_words:
            if len(w) >= 3 and w in norm_text and w != common_surname:
                return True
        # Check other words in short name (e.g. first names if they exist)
        for w in clean_short_words[:-1]:
            if len(w) >= 3 and w in norm_text:
                return True
                
    return False

def find_fifa_player_match(wiki_name, df):
    wiki_norm = normalize_text(wiki_name)
    wiki_words = [w for w in wiki_norm.split() if w not in ["captain", "vice-captain", "gk", "df", "mf", "fw", "(captain)", "(c)"]]
    if not wiki_words:
        return None
        
    wiki_clean_words = [w for w in wiki_words if w not in ["jr", "ii", "iii"]]
    wiki_surname = wiki_clean_words[-1] if wiki_clean_words else ""
    wiki_first_names = wiki_clean_words[:-1] if len(wiki_clean_words) > 1 else []
    
    # 1. Whole word match on long_name
    for idx, row in df.iterrows():
        long_norm = normalize_text(str(row.get('long_name', '')))
        long_words = long_norm.split()
        if all(any(ww == lw for lw in long_words) for ww in wiki_words):
            long_clean_words = [w for w in long_words if w not in ["jr", "ii", "iii"]]
            if long_clean_words and wiki_surname and long_clean_words[-1] == wiki_surname:
                return row
            
    # 2. Whole word match on short name with first name/initial checks
    best_match = None
    best_score = 0
    for idx, row in df.iterrows():
        short_norm = normalize_text(str(row.get('short_name', '')))
        short_words = [w for w in short_norm.split() if not w.endswith('.')]
        short_clean_words = [w for w in short_words if w not in ["jr", "ii", "iii"]]
        if short_clean_words and all(any(sc_w == ww for ww in wiki_words) for sc_w in short_clean_words):
            if wiki_surname and short_clean_words[-1] == wiki_surname:
                # First name validation
                long_norm = normalize_text(str(row.get('long_name', '')))
                long_words = long_norm.split()
                first_name_match = True
                if wiki_first_names:
                    first_name_match = any(fn in long_words for fn in wiki_first_names)
                    short_initials = [w[0] for w in short_norm.split() if w.endswith('.')]
                    if short_initials and not first_name_match:
                        first_name_match = any(fn[0] == ini for fn in wiki_first_names for ini in short_initials)
                
                if first_name_match:
                    score = len(short_clean_words)
                    if score > best_score:
                        best_score = score
                        best_match = row
                
    return best_match


class DynamicAdjuster:
    def __init__(self):
        from dotenv import load_dotenv
        load_dotenv()
        self.api_key = os.getenv("GEMINI_API_KEY")
        if self.api_key and self.api_key != "your_gemini_api_key_here":
            genai.configure(api_key=self.api_key)
            self.llm = genai.GenerativeModel('gemini-1.5-flash')
        else:
            self.llm = None

    def get_adjustments(self, team_name, manual_overrides=None):
        """
        Returns dynamic multipliers for attack and defense.
        """
        if manual_overrides:
            atk_mod = manual_overrides.get('morale', 1.0) * manual_overrides.get('injuries_atk', 1.0)
            def_mod = manual_overrides.get('injuries_def', 1.0)
            return {"attack_modifier": atk_mod, "defense_modifier": def_mod, "summary": "Manual overrides applied."}
            
        if not self.llm:
            return {"attack_modifier": 1.0, "defense_modifier": 1.0, "summary": "No LLM key. Base stats used."}

        prompt = f"""
        Analyze current news and squad status for the {team_name} national football team.
        Consider injuries, current form, manager tactics, and overall morale.
        Provide a JSON output with the following keys:
        - attack_modifier: A float around 1.0 (e.g., 1.05 if attack is strong, 0.90 if star striker injured)
        - defense_modifier: A float around 1.0 (e.g., 0.95 if defense is leaky, 1.10 if very solid)
        - summary: A 2-sentence summary of why you chose these modifiers.
        Respond ONLY with valid JSON.
        """
        try:
            response = self.llm.generate_content(prompt)
            text = response.text.strip()
            if text.startswith("```json"):
                text = text[7:-3]
            elif text.startswith("```"):
                text = text[3:-3]
            data = json.loads(text)
            return data
        except Exception as e:
            return {"attack_modifier": 1.0, "defense_modifier": 1.0, "summary": f"Error fetching dynamic data: {str(e)}"}

    def get_upcoming_fixtures(self):
        """
        Fetches the real upcoming World Cup 2026 schedule from fixturedownload.com.
        """
        # Load teams list dynamically to filter
        model_dir = os.path.dirname(os.path.abspath(__file__))
        teams_path = os.path.join(os.path.dirname(model_dir), "data", "teams.json")
        allowed_teams = set()
        if os.path.exists(teams_path):
            try:
                with open(teams_path, "r") as f:
                    teams = json.load(f)
                    allowed_teams = {t['name'] for t in teams}
            except Exception:
                pass
                
        if not allowed_teams:
            allowed_teams = {"Argentina", "France", "Brazil", "England", "Spain", "Germany", "Portugal", "Italy", "Netherlands", "United States", "Mexico", "Japan", "Morocco", "Senegal", "South Korea", "Canada", "Bosnia and Herzegovina"}

        # Current date string
        today_str = datetime.date.today().strftime('%Y-%m-%d')

        # Fallback list including the upcoming Canada vs Bosnia match
        fallback = [
            {"date": today_str, "team_a": "Canada", "team_b": "Bosnia and Herzegovina", "stage": "Friendlies", "stadium": "BC Place"},
            {"date": "2026-06-15", "team_a": "United States", "team_b": "England", "stage": "Group Stage", "stadium": "MetLife Stadium"},
            {"date": "2026-06-18", "team_a": "Argentina", "team_b": "Mexico", "stage": "Group Stage", "stadium": "Azteca Stadium"},
            {"date": "2026-06-20", "team_a": "France", "team_b": "Germany", "stage": "Group Stage", "stadium": "SoFi Stadium"},
            {"date": "2026-06-22", "team_a": "Brazil", "team_b": "Spain", "stage": "Group Stage", "stadium": "Hard Rock Stadium"}
        ]
        
        FEED_TO_DB_MAP = {
            "USA": "United States",
            "Türkiye": "Turkey",
            "IR Iran": "Iran",
            "Korea Republic": "South Korea",
            "Côte d'Ivoire": "Ivory Coast"
        }

        try:
            import requests
            url = "https://fixturedownload.com/feed/json/fifa-world-cup-2026"
            response = requests.get(url, timeout=5)
            response.raise_for_status()
            fixtures = response.json()
            
            upcoming = []
            for f in fixtures:
                home = f.get('HomeTeam')
                away = f.get('AwayTeam')
                
                # Filter out knockout placeholders like "1C", "2F", "To be announced"
                if not home or not away or home in ["To be announced", "TBD"] or away in ["To be announced", "TBD"]:
                    continue
                    
                home_db = FEED_TO_DB_MAP.get(home, home)
                away_db = FEED_TO_DB_MAP.get(away, away)
                    
                # Ensure both teams are in our target list so we can simulate them
                if home_db not in allowed_teams or away_db not in allowed_teams:
                    continue
                    
                date_str = f.get('DateUtc', '').split(' ')[0]
                
                # We want matches that are scheduled on or after today, OR haven't played yet
                is_future = date_str >= today_str or (f.get('HomeTeamScore') is None)
                if not is_future:
                    continue
                    
                stage = f.get('Group') or f.get('RoundNumber') or "Group Stage"
                if isinstance(stage, int):
                    stage = f"Round {stage}"
                    
                upcoming.append({
                    "date": date_str,
                    "team_a": home_db,
                    "team_b": away_db,
                    "stage": stage,
                    "stadium": f.get('Location', 'World Cup Stadium')
                })
                
            # Sort by date
            upcoming.sort(key=lambda x: x['date'])
            
            if len(upcoming) > 0:
                return upcoming[:6] # Return the next 6 matches
            return fallback
            
        except Exception as e:
            print(f"Error fetching live fixtures feed: {e}")
            return fallback


    def scrape_match_predictions(self, team_a, team_b):
        """
        Queries Mojeek and DuckDuckGo Lite for match predictions,
        downloads prediction websites, and parses text for BTTS, Winner, and Correct Score.
        """
        print(f"\033[95m[AI PREDICTIONS]\033[0m Starting web prediction scan for {team_a} vs {team_b}...")
        
        # 1. Query search engines
        query = f"{team_a} vs {team_b} correct score prediction betting tips"
        
        results = []
        
        # Try DuckDuckGo Lite first
        ddg_url = "https://lite.duckduckgo.com/lite/"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
        }
        try:
            print(f"\033[95m[AI PREDICTIONS]\033[0m Querying DuckDuckGo Lite...")
            response = requests.post(ddg_url, data={"q": query}, headers=headers, timeout=5)
            if response.status_code == 200:
                html_text = response.text
                snippets = re.findall(r"<td class=['\"]result-snippet['\"][^>]*>(.*?)</td>", html_text, re.DOTALL)
                titles = re.findall(r"<a[^>]+class=['\"]result-link['\"][^>]*>(.*?)</a>", html_text, re.DOTALL)
                links = re.findall(r'<a[^>]+href="([^"]+)"[^>]*class=["\']result-link["\']', html_text)
                if not links:
                    links = re.findall(r'<a[^>]+class=["\']result-link["\'][^>]*href="([^"]+)"', html_text)
                for i in range(min(len(snippets), len(titles), len(links))):
                    clean_s = re.sub(r'<[^>]+>', '', snippets[i]).strip()
                    clean_t = re.sub(r'<[^>]+>', '', titles[i]).strip()
                    results.append({
                        "url": links[i],
                        "title": html_lib.unescape(clean_t),
                        "snippet": html_lib.unescape(clean_s)
                    })
        except Exception as e:
            print(f"\033[91m[AI PREDICTIONS ERROR]\033[0m DDG error: {e}")
            
        # Also query Mojeek search engine to combine results (increasing coverage)
        print(f"\033[95m[AI PREDICTIONS]\033[0m Querying Mojeek search...")
        mojeek_url = "https://www.mojeek.com/search"
        try:
            response = requests.get(mojeek_url, params={"q": query}, headers=headers, timeout=5)
            if response.status_code == 200:
                html_text = response.text
                links = re.findall(r'href=["\'](https?://[^"\']+)["\']', html_text)
                snippets = re.findall(r'<p class=["\']s["\']>(.*?)</p>', html_text, re.DOTALL)
                titles = re.findall(r'<a[^>]+class=["\']ob["\'][^>]*>(.*?)</a>', html_text, re.DOTALL)
                if not titles:
                    titles = re.findall(r'<a[^>]+class=["\']title["\'][^>]*>(.*?)</a>', html_text, re.DOTALL)
                ext_links = [l for l in links if "mojeek" not in l and "w3.org" not in l]
                for i in range(min(len(ext_links), len(snippets))):
                    clean_s = re.sub(r'<[^>]+>', '', snippets[i]).strip()
                    title_text = titles[i] if i < len(titles) else "Football Prediction"
                    clean_t = re.sub(r'<[^>]+>', '', title_text).strip()
                    results.append({
                        "url": ext_links[i],
                        "title": html_lib.unescape(clean_t),
                        "snippet": html_lib.unescape(clean_s)
                    })
        except Exception as e:
            print(f"\033[91m[AI PREDICTIONS ERROR]\033[0m Mojeek error: {e}")

        # Combine text for heuristics
        combined_text = ""
        prediction_sources_parsed = 0
        
        # 2. Fetch external prediction pages
        exclude_domains = ["mojeek.com", "duckduckgo.com", "google.com", "w3.org", "wikipedia.org", "facebook.com", "twitter.com", "instagram.com", "youtube.com", "linkedin.com", "pinterest.com", "reddit.com", "tiktok.com"]
        
        # Prioritize tipping domains
        tipping_keywords = ["sportsmole", "racingpost", "mightytips", "footballpredictions", "betclan", "windrawwin", "forebet", "olbg", "prediction", "tips", "betting", "vitibet", "zulubet", "betensured", "predictz", "soccervista", "tips180", "freepredictions", "statarea", "kickoff", "whoscored", "squawka", "espn", "goal", "skysports", "athletic", "eurofootball", "footballtips", "mrfixitstips", "bettingclosed", "correctscore"]
        
        def is_tipping_url(url):
            url_lower = url.lower()
            return any(keyword in url_lower for keyword in tipping_keywords)
            
        # Sort results so tipping URLs come first, maintaining relative order otherwise
        results_sorted = sorted(results, key=lambda x: 0 if is_tipping_url(x["url"]) else 1)
        
        fetched_urls = []
        for res in results_sorted:
            url_str = res["url"]
            if not any(dom in url_str.lower() for dom in exclude_domains) and url_str not in fetched_urls:
                fetched_urls.append(url_str)
                if len(fetched_urls) >= 6:  # Limit to 6 external fetches
                    break
                    
        for url_str in fetched_urls:
            print(f"\033[95m[AI PREDICTIONS]\033[0m Scraping tipping page: {url_str}...")
            try:
                response = requests.get(url_str, headers=headers, timeout=7)
                if response.status_code == 200:
                    html_text = response.text
                    paragraphs = re.findall(r'<p[^>]*>(.*?)</p>', html_text, re.DOTALL)
                    headings = re.findall(r'<h[1-4][^>]*>(.*?)</h[1-4]>', html_text, re.DOTALL)
                    page_text = " ".join([re.sub(r'<[^>]+>', '', p).strip() for p in paragraphs + headings])
                    combined_text += " " + html_lib.unescape(page_text)
                    prediction_sources_parsed += 1
            except Exception as e:
                print(f"\033[91m[AI PREDICTIONS ERROR]\033[0m Failed to fetch {url_str}: {e}")

        # Add all titles and snippets from search results to combined text as fallback
        for res in results:
            combined_text += f" {res['title']} {res['snippet']}"
            
        combined_text = re.sub(r'\s+', ' ', combined_text)
        text_lower = combined_text.lower()
        
        # Heuristics parsing
        # 1. Parse BTTS
        btts_patterns = [
            r"both teams to score",
            r"btts",
            r"both teams score"
        ]
        btts_predicted = False
        for pat in btts_patterns:
            if re.search(pat, text_lower):
                negation = re.search(r"(?:not|no|against)\s+(?:btts|both teams to score|both teams score)", text_lower)
                if not negation:
                    btts_predicted = True
                    break
                    
        # 2. Parse Winner
        winner_predicted = None
        team_a_l = team_a.lower()
        team_b_l = team_b.lower()
        
        win_patterns_a = [
            f"{team_a_l} to win", f"back {team_a_l}", f"win for {team_a_l}",
            f"{team_a_l} should win", f"{team_a_l} fancied to", f"victory for {team_a_l}",
            f"{team_a_l} to outscore"
        ]
        win_patterns_b = [
            f"{team_b_l} to win", f"back {team_b_l}", f"win for {team_b_l}",
            f"{team_b_l} should win", f"{team_b_l} fancied to", f"victory for {team_b_l}",
            f"{team_b_l} to outscore"
        ]
        
        for pat in win_patterns_a:
            if re.search(pat, text_lower):
                winner_predicted = team_a
                break
        if not winner_predicted:
            for pat in win_patterns_b:
                if re.search(pat, text_lower):
                    winner_predicted = team_b
                    break
                    
        # 3. Parse Correct Scores (limit numbers <= 5 to avoid odds)
        score_patterns = [
            r"correct score.*?(?:prediction|is|of)?\s*([0-5])\s*[-:]\s*([0-5])",
            r"predict.*?(?:score|scoreline).*?([0-5])\s*[-:]\s*([0-5])",
            r"score\s*prediction.*?(?:is|of)?\s*([0-5])\s*[-:]\s*([0-5])",
            r"([0-5])\s*[-:]\s*([0-5])\s*correct score",
            # Additional deep score prediction patterns
            r"(?:predicted|expected|correct)\s+score\s*(?:line)?\s*(?:is|of|:)?\s*([0-5])\s*[-:]\s*([0-5])",
            r"prediction\s*(?:is|:)?\s*([0-5])\s*[-:]\s*([0-5])",
            r"tips?\s*(?:is|of|:)?\s*([0-5])\s*[-:]\s*([0-5])",
            r"([0-5])\s*[-:]\s*([0-5])\s+(?:draw|win|victory|defeat|stalemate|prediction|tip)",
            rf"(?:{team_a_l}|{team_b_l})\s+(?:to\s+win\s+|to\s+draw\s+|win\s+|score\s+)?([0-5])\s*[-:]\s*([0-5])",
            rf"([0-5])\s*[-:]\s*([0-5])\s+for\s+(?:{team_a_l}|{team_b_l})",
            # Flexible pattern matching colon/dashes with team tips
            r"(?:predict|prediction|preview|tip|tips|score|scoreline|draw|win|victory|defeat)\s+(?:[a-z]+\s+){0,3}?([0-5])\s*[-:]\s*([0-5])"
        ]
        scores_found = []
        for pat in score_patterns:
            matches = re.findall(pat, text_lower)
            for m in matches:
                scores_found.append((int(m[0]), int(m[1])))
                
        # Filter scores based on parsed BTTS and winner predictions to remove contradictions
        filtered_scores = scores_found
        if btts_predicted:
            if winner_predicted == team_a:
                filtered_scores = [s for s in filtered_scores if s[0] > s[1] and s[0] >= 1 and s[1] >= 1]
            elif winner_predicted == team_b:
                filtered_scores = [s for s in filtered_scores if s[1] > s[0] and s[0] >= 1 and s[1] >= 1]
            else:
                filtered_scores = [s for s in filtered_scores if s[0] >= 1 and s[1] >= 1]
        elif winner_predicted:
            if winner_predicted == team_a:
                filtered_scores = [s for s in filtered_scores if s[0] > s[1] and s[1] == 0]
            elif winner_predicted == team_b:
                filtered_scores = [s for s in filtered_scores if s[1] > s[0] and s[0] == 0]
        
        # Count frequency of each score
        from collections import Counter
        counts = Counter(filtered_scores)
        
        # Sort by frequency count (descending) and then by score values
        sorted_scores = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        
        # Extract unique scores for backwards compatibility (keeping the sort order of popularity!)
        unique_scores = [item[0] for item in sorted_scores]
        
        # Format for UI display
        scores_popularity = [{"home": item[0][0], "away": item[0][1], "count": item[1]} for item in sorted_scores]
        
        print(f"\033[95m[AI PREDICTIONS]\033[0m Scan Complete. Winner: {winner_predicted}, BTTS: {btts_predicted}, Scores: {unique_scores}")
        
        return {
            "btts_predicted": btts_predicted,
            "winner_predicted": winner_predicted,
            "predicted_scores": unique_scores,
            "predicted_scores_popularity": scores_popularity,
            "sources_parsed": prediction_sources_parsed
        }

    def analyze_match_squads(self, team_a, team_b, roster_a, roster_b):
        """
        Searches the web for latest injury, suspension, and lineup news for team_a and team_b.
        Cross-references with roster_a and roster_b to identify which players are out/injured.
        """
        print(f"\033[95m[AI NEWS]\033[0m Starting news scan for {team_a} vs {team_b} to check squad conditions...")
        fallback = {
            "team_a_injured": [],
            "team_b_injured": [],
            "team_a_context": "Squad is in stable condition.",
            "team_b_context": "Squad is in stable condition.",
            "team_a_morale": 1.0,
            "team_b_morale": 1.0
        }

        injury_keywords = [
            "injury", "injured", "out", "doubt", "doubtful", "ruled out", "hamstring", "knee", "ankle",
            "muscle", "calf", "groin", "thigh", "achilles", "ligament", "torn", "fracture", "broken",
            "sprain", "knock", "strain", "fitness", "fit", "bench", "rested", "sidelined", "suspend",
            "suspended", "suspension", "unavailable", "miss", "missing", "absent", "squad", "lineup",
            "form", "bench"
        ]

        def fetch_news(team_name):
            q_str = f"{team_name} football team injuries news"
            headers = {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }
            results = []
            
            # Query DuckDuckGo Lite
            try:
                print(f"\033[95m[AI NEWS]\033[0m Fetching news for \"{team_name}\" from DuckDuckGo Lite...")
                url = "https://lite.duckduckgo.com/lite/"
                response = requests.post(url, data={"q": q_str}, headers=headers, timeout=8)
                if response.status_code == 200:
                    html_text = response.text
                    snippets = re.findall(r"<td class=['\"]result-snippet['\"][^>]*>(.*?)</td>", html_text, re.DOTALL)
                    titles = re.findall(r"<a[^>]+class=['\"]result-link['\"][^>]*>(.*?)</a>", html_text, re.DOTALL)
                    links = re.findall(r'<a[^>]+href="([^"]+)"[^>]*class=["\']result-link["\']', html_text)
                    if not links:
                        links = re.findall(r'<a[^>]+class=["\']result-link["\'][^>]*href="([^"]+)"', html_text)
                    for i in range(min(len(snippets), len(titles), len(links))):
                        clean_s = re.sub(r'<[^>]+>', '', snippets[i]).strip()
                        clean_t = re.sub(r'<[^>]+>', '', titles[i]).strip()
                        results.append({
                            "url": links[i],
                            "title": html_lib.unescape(clean_t),
                            "snippet": html_lib.unescape(clean_s)
                        })
            except Exception as e:
                print(f"\033[91m[AI NEWS ERROR]\033[0m DDG news error: {e}")
                
            # Query Mojeek search engine to combine results (increasing news coverage)
            print(f"\033[95m[AI NEWS]\033[0m Fetching news for \"{team_name}\" from Mojeek search...")
            mojeek_url = "https://www.mojeek.com/search"
            try:
                response = requests.get(mojeek_url, params={"q": q_str}, headers=headers, timeout=8)
                if response.status_code == 200:
                    html_text = response.text
                    links = re.findall(r'href=["\'](https?://[^"\']+)["\']', html_text)
                    snippets = re.findall(r'<p class=["\']s["\']>(.*?)</p>', html_text, re.DOTALL)
                    titles = re.findall(r'<a[^>]+class=["\']ob["\'][^>]*>(.*?)</a>', html_text, re.DOTALL)
                    if not titles:
                        titles = re.findall(r'<a[^>]+class=["\']title["\'][^>]*>(.*?)</a>', html_text, re.DOTALL)
                    ext_links = [l for l in links if "mojeek" not in l and "w3.org" not in l]
                    for i in range(min(len(ext_links), len(snippets))):
                        clean_s = re.sub(r'<[^>]+>', '', snippets[i]).strip()
                        title_text = titles[i] if i < len(titles) else "Football Injury News"
                        clean_t = re.sub(r'<[^>]+>', '', title_text).strip()
                        results.append({
                            "url": ext_links[i],
                            "title": html_lib.unescape(clean_t),
                            "snippet": html_lib.unescape(clean_s)
                        })
            except Exception as e:
                print(f"\033[91m[AI NEWS ERROR]\033[0m Mojeek news error: {e}")

            # 3. Follow and scrape top 4 actual news articles
            exclude_domains = ["mojeek.com", "duckduckgo.com", "google.com", "w3.org", "wikipedia.org", "facebook.com", "twitter.com", "instagram.com", "youtube.com", "linkedin.com", "pinterest.com", "reddit.com", "tiktok.com"]
            fetched_urls = []
            for item in results:
                url_str = item.get("url", "")
                if url_str and not any(dom in url_str.lower() for dom in exclude_domains) and url_str not in fetched_urls:
                    fetched_urls.append((url_str, item))
                    if len(fetched_urls) >= 4:
                        break
                        
            for url_str, item in fetched_urls:
                print(f"\033[95m[AI NEWS]\033[0m Scraping full article: {url_str}...")
                try:
                    response = requests.get(url_str, headers=headers, timeout=5)
                    if response.status_code == 200:
                        html_text = response.text
                        paragraphs = re.findall(r'<p[^>]*>(.*?)</p>', html_text, re.DOTALL)
                        headings = re.findall(r'<h[1-4][^>]*>(.*?)</h[1-4]>', html_text, re.DOTALL)
                        page_text = " ".join([re.sub(r'<[^>]+>', '', p).strip() for p in paragraphs + headings])
                        item["body_text"] = html_lib.unescape(page_text)
                except Exception as e:
                    print(f"\033[91m[AI NEWS ERROR]\033[0m Failed to scrape article {url_str}: {e}")
                    
            print(f"\033[95m[AI NEWS]\033[0m Retrieved {len(results)} search results for news.")
            return results

        # Analyze team_a
        news_a = fetch_news(team_a)
        injured_a = []
        context_a_parts = []
        
        norm_texts_a = []
        for item in news_a:
            combined = f"{item['title']} {item['snippet']} {item.get('body_text', '')}"
            norm_texts_a.append(normalize_text(combined))
            
        print(f"\033[95m[AI NEWS]\033[0m Scanning {team_a} roster of {len(roster_a)} players against news...")
        for p in roster_a:
            is_injured = False
            matched_text = ""
            for norm_text in norm_texts_a:
                if player_matches_text(p, norm_text, roster_a):
                    if any(kw in norm_text for kw in injury_keywords):
                        is_injured = True
                        matched_text = norm_text
                        break
            if is_injured:
                print(f"\033[93m[AI NEWS MATCH]\033[0m Matched player {p['name']} as injured/sidelined. Context: \"...{matched_text[:90]}...\"")
                injured_a.append(p['name'])
                
        for item in news_a:
            combined = f"{item['title']} {item['snippet']}"
            norm_combined = normalize_text(combined)
            is_relevant = normalize_text(team_a) in norm_combined or any(normalize_text(p) in norm_combined for p in injured_a)
            if is_relevant:
                desc = item['snippet'] if len(item['snippet']) > 20 else item['title']
                if not desc.endswith(('.', '!', '?')):
                    desc += '.'
                if desc not in context_a_parts:
                    context_a_parts.append(desc)
                    if len(context_a_parts) >= 2:
                        break
                        
        if context_a_parts:
            context_a = " ".join(context_a_parts)
        else:
            context_a = f"Squad is in stable condition. No major recent injury concerns found for {team_a}."

        if injured_a:
            print(f"\033[95m[AI NEWS]\033[0m {team_a} Injured players detected: {', '.join(injured_a)}")
        else:
            print(f"\033[95m[AI NEWS]\033[0m No injury matches found for {team_a}.")

        morale_a = 1.0
        for p in roster_a:
            if p['name'] in injured_a:
                if p.get('overall', 70) >= 85:
                    morale_a -= 0.04
                else:
                    morale_a -= 0.02
        morale_a = max(0.85, min(1.15, round(morale_a, 2)))
        print(f"\033[95m[AI NEWS]\033[0m Calculated Morale Multiplier for {team_a}: {morale_a}")

        # Analyze team_b
        news_b = fetch_news(team_b)
        injured_b = []
        context_b_parts = []
        
        norm_texts_b = []
        for item in news_b:
            combined = f"{item['title']} {item['snippet']} {item.get('body_text', '')}"
            norm_texts_b.append(normalize_text(combined))
            
        print(f"\033[95m[AI NEWS]\033[0m Scanning {team_b} roster of {len(roster_b)} players against news...")
        for p in roster_b:
            is_injured = False
            matched_text = ""
            for norm_text in norm_texts_b:
                if player_matches_text(p, norm_text, roster_b):
                    if any(kw in norm_text for kw in injury_keywords):
                        is_injured = True
                        matched_text = norm_text
                        break
            if is_injured:
                print(f"\033[93m[AI NEWS MATCH]\033[0m Matched player {p['name']} as injured/sidelined. Context: \"...{matched_text[:90]}...\"")
                injured_b.append(p['name'])
                
        for item in news_b:
            combined = f"{item['title']} {item['snippet']}"
            norm_combined = normalize_text(combined)
            is_relevant = normalize_text(team_b) in norm_combined or any(normalize_text(p) in norm_combined for p in injured_b)
            if is_relevant:
                desc = item['snippet'] if len(item['snippet']) > 20 else item['title']
                if not desc.endswith(('.', '!', '?')):
                    desc += '.'
                if desc not in context_b_parts:
                    context_b_parts.append(desc)
                    if len(context_b_parts) >= 2:
                        break
                        
        if context_b_parts:
            context_b = " ".join(context_b_parts)
        else:
            context_b = f"Squad is in stable condition. No major recent injury concerns found for {team_b}."

        if injured_b:
            print(f"\033[95m[AI NEWS]\033[0m {team_b} Injured players detected: {', '.join(injured_b)}")
        else:
            print(f"\033[95m[AI NEWS]\033[0m No injury matches found for {team_b}.")

        morale_b = 1.0
        for p in roster_b:
            if p['name'] in injured_b:
                if p.get('overall', 70) >= 85:
                    morale_b -= 0.04
                else:
                    morale_b -= 0.02
        morale_b = max(0.85, min(1.15, round(morale_b, 2)))
        print(f"\033[95m[AI NEWS]\033[0m Calculated Morale Multiplier for {team_b}: {morale_b}")

        # 3. Scrape Match Predictions & Tips
        preds = self.scrape_match_predictions(team_a, team_b)
        
        # Calculate modifiers from predictions
        team_a_atk_mod = 1.0
        team_a_def_mod = 1.0
        team_b_atk_mod = 1.0
        team_b_def_mod = 1.0
        
        if preds["winner_predicted"] == team_a:
            team_a_atk_mod = 1.30
            team_b_def_mod = 1.15
            if preds["btts_predicted"]:
                team_b_atk_mod = 1.25
                team_a_def_mod = 1.10
        elif preds["winner_predicted"] == team_b:
            team_b_atk_mod = 1.30
            team_a_def_mod = 1.15
            if preds["btts_predicted"]:
                team_a_atk_mod = 1.25
                team_b_def_mod = 1.10
        elif preds["btts_predicted"]:
            team_a_atk_mod = 1.25
            team_b_atk_mod = 1.25
            
        pred_summary = ""
        if preds["winner_predicted"]:
            pred_summary += f" Web predictions favor a {preds['winner_predicted']} victory."
        if preds["btts_predicted"]:
            pred_summary += " Experts predict both teams will score (BTTS)."
        if preds["predicted_scores"]:
            score_strs = [f"{s[0]}-{s[1]}" for s in preds["predicted_scores"]]
            pred_summary += f" Predicted scorelines: {', '.join(score_strs)}."
            
        if pred_summary:
            context_a += f" [Tips News]:{pred_summary}"
            context_b += f" [Tips News]:{pred_summary}"

        # 4. Scrape Venue/Weather & Recent Form
        venue_weather = self.simulate_match_venue_and_weather(team_a, team_b)
        form_a = self.scrape_recent_form(team_a)
        form_b = self.scrape_recent_form(team_b)
        h2h_data = self.scrape_h2h_record(team_a, team_b)
        bookmaker_odds = self.scrape_bookmaker_odds(team_a, team_b)

        h2h_summary = ""
        if h2h_data and h2h_data.get("total", 0) > 0:
            h2h_summary = f" [H2H History]: Played {h2h_data['total']}, {team_a} wins: {h2h_data['team_a_wins']}, {team_b} wins: {h2h_data['team_b_wins']}, draws: {h2h_data['draws']}."
            context_a += h2h_summary
            context_b += h2h_summary

        return {
            "team_a_injured": injured_a,
            "team_b_injured": injured_b,
            "team_a_context": context_a,
            "team_b_context": context_b,
            "team_a_morale": morale_a,
            "team_b_morale": morale_b,
            "team_a_atk_mod": team_a_atk_mod,
            "team_a_def_mod": team_a_def_mod,
            "team_b_atk_mod": team_b_atk_mod,
            "team_b_def_mod": team_b_def_mod,
            "btts_predicted": preds["btts_predicted"],
            "winner_predicted": preds["winner_predicted"],
            "predicted_scores": preds["predicted_scores"],
            "predicted_scores_popularity": preds.get("predicted_scores_popularity", []),
            "venue_weather": venue_weather,
            "form_a": form_a,
            "form_b": form_b,
            "h2h_data": h2h_data,
            "bookmaker_odds": bookmaker_odds
        }

    def fetch_live_squad(self, team_name):
        """
        Queries Wikipedia opensearch to find the team's Wikipedia URL,
        downloads the HTML page, parses the Current squad table,
        and matches players against data/players.csv to retrieve ratings/stats.
        """
        import pandas as pd
        
        print(f"\033[94m[LIVE ROSTER]\033[0m Initiating squad fetch for \"{team_name}\"...")
        headers = {
            "User-Agent": "WorldCupPredictorApp/1.0 (contact@worldcupapp.com) Python-requests"
        }
        search_query = team_name
        if team_name == "United States":
            search_query = "United States men's national soccer team"
        else:
            search_query = f"{team_name} national football team"
            
        url = f"https://en.wikipedia.org/w/api.php?action=opensearch&search={search_query.replace(' ', '+')}&limit=1&namespace=0&format=json"
        
        print(f"\033[94m[LIVE ROSTER]\033[0m Searching Wikipedia for page: \"{search_query}\"...")
        wiki_url = None
        try:
            response = requests.get(url, headers=headers, timeout=5)
            if response.status_code == 200:
                data = response.json()
                if len(data) > 3 and data[3]:
                    wiki_url = data[3][0]
                    print(f"\033[94m[LIVE ROSTER]\033[0m Found Wikipedia URL from API search: {wiki_url}")
        except Exception as e:
            print(f"\033[91m[LIVE ROSTER ERROR]\033[0m Error searching Wikipedia for {team_name}: {e}")
            
        if not wiki_url:
            escaped_team = team_name.replace(" ", "_")
            if team_name == "United States":
                wiki_url = "https://en.wikipedia.org/wiki/United_States_men%27s_national_soccer_team"
            else:
                wiki_url = f"https://en.wikipedia.org/wiki/{escaped_team}_national_football_team"
            print(f"\033[93m[LIVE ROSTER]\033[0m API search yielded no results. Using fallback URL: {wiki_url}")
                
        try:
            print(f"\033[94m[LIVE ROSTER]\033[0m Downloading Wikipedia squad page from: {wiki_url}...")
            response = requests.get(wiki_url, headers=headers, timeout=10)
            if response.status_code != 200:
                print(f"\033[91m[LIVE ROSTER ERROR]\033[0m Failed to download page (HTTP Status {response.status_code})")
                return []
            html_text = response.text
        except Exception as e:
            print(f"\033[91m[LIVE ROSTER ERROR]\033[0m Error downloading squad page for {team_name}: {e}")
            return []
            
        match = re.search(r'id="Current_squad"', html_text)
        if not match:
            match = re.search(r'id="Players"', html_text)
            if not match:
                print(f"\033[91m[LIVE ROSTER ERROR]\033[0m Could not locate 'Current squad' or 'Players' anchor in HTML.")
                return []
                
        start_idx = match.start()
        table_match = re.search(r'<table[^>]*>(.*?)</table>', html_text[start_idx:], re.DOTALL)
        if not table_match:
            print(f"\033[91m[LIVE ROSTER ERROR]\033[0m Could not locate table container following squad anchor in HTML.")
            return []
            
        table_content = table_match.group(1)
        rows = re.findall(r'<tr[^>]*>(.*?)</tr>', table_content, re.DOTALL)
        
        parsed_players = []
        
        for row in rows:
            if "<th scope=\"col\"" in row or "colspan=" in row:
                continue
            cells = re.findall(r'<(td|th)[^>]*>(.*?)</\1>', row, re.DOTALL)
            if not cells or len(cells) < 4:
                continue
            # Skip header row that contains only th elements
            if not any(c[0] == 'td' for c in cells):
                continue
                
            def clean_text(cell_content):
                t = re.sub(r'<[^>]+>', '', cell_content).strip()
                return html_lib.unescape(t)
                
            no = clean_text(cells[0][1])
            pos = clean_text(cells[1][1])
            player_name = clean_text(cells[2][1])
            dob_age = clean_text(cells[3][1])
            age_match = re.search(r'\(age\s+(\d+)\)', dob_age)
            age = int(age_match.group(1)) if age_match else 25
            
            pos_upper = pos.upper()
            if "GK" in pos_upper:
                group = "GK"
                fifa_pos = "GK"
            elif "DF" in pos_upper or "DEF" in pos_upper:
                group = "Defense"
                fifa_pos = "CB"
            elif "MF" in pos_upper or "MID" in pos_upper:
                group = "Midfield"
                fifa_pos = "CM"
            elif "FW" in pos_upper or "FOR" in pos_upper or "ST" in pos_upper:
                group = "Attack"
                fifa_pos = "ST"
            else:
                group = "Other"
                fifa_pos = "SUB"
                
            parsed_players.append({
                "number": no,
                "name": player_name,
                "position": fifa_pos,
                "group": group,
                "age": age
            })
            
        print(f"\033[94m[LIVE ROSTER]\033[0m Successfully parsed {len(parsed_players)} players from HTML table.")
        if not parsed_players:
            return []
            
        model_dir = os.path.dirname(os.path.abspath(__file__))
        players_path = os.path.join(os.path.dirname(model_dir), "data", "players.csv")
        df_players = None
        if os.path.exists(players_path):
            try:
                print(f"\033[94m[LIVE ROSTER]\033[0m Loading database player reference ({players_path})...")
                df_players = pd.read_csv(players_path, low_memory=False)
            except Exception as e:
                print(f"\033[91m[LIVE ROSTER ERROR]\033[0m Error loading players database: {e}")
                
        def get_position_group(position):
            pos_clean = position.split(',')[0].strip()
            if pos_clean in ['ST', 'CF', 'RW', 'LW', 'RF', 'LF']:
                return 'Attack'
            elif pos_clean in ['CM', 'CAM', 'CDM', 'LM', 'RM']:
                return 'Midfield'
            elif pos_clean in ['CB', 'LB', 'RB', 'LWB', 'RWB']:
                return 'Defense'
            elif pos_clean in ['GK']:
                return 'GK'
            else:
                return 'Other'
                
        enriched_roster = []
        fake_id_counter = 9900000
        matched_count = 0
        generated_count = 0
        
        print(f"\033[94m[LIVE ROSTER]\033[0m Cross-referencing parsed roster with FIFA 22 stats database...")
        for p in parsed_players:
            match = None
            if df_players is not None:
                match = find_fifa_player_match(p['name'], df_players)
                
            if match is not None:
                matched_count += 1
                pos = match['player_positions'].split(',')[0].strip()
                grp = get_position_group(pos)
                
                player_info = {
                    "sofifa_id": int(match['sofifa_id']),
                    "name": match['short_name'],
                    "long_name": match['long_name'],
                    "position": pos,
                    "group": grp,
                    "overall": int(match['overall']),
                    "age": int(match['age']),
                    "stats": {
                        "pace": int(match['pace']) if pd.notna(match['pace']) else 0,
                        "shooting": int(match['shooting']) if pd.notna(match['shooting']) else 0,
                        "passing": int(match['passing']) if pd.notna(match['passing']) else 0,
                        "dribbling": int(match['dribbling']) if pd.notna(match['dribbling']) else 0,
                        "defending": int(match['defending']) if pd.notna(match['defending']) else 0,
                        "physical": int(match['physic']) if pd.notna(match['physic']) else 0,
                        "gk_diving": int(match['goalkeeping_diving']) if pd.notna(match['goalkeeping_diving']) else 0,
                        "gk_handling": int(match['goalkeeping_handling']) if pd.notna(match['goalkeeping_handling']) else 0,
                        "gk_kicking": int(match['goalkeeping_kicking']) if pd.notna(match['goalkeeping_kicking']) else 0,
                        "gk_positioning": int(match['goalkeeping_positioning']) if pd.notna(match['goalkeeping_positioning']) else 0,
                        "gk_reflexes": int(match['goalkeeping_reflexes']) if pd.notna(match['goalkeeping_reflexes']) else 0
                    }
                }
            else:
                generated_count += 1
                fake_id_counter += 1
                name_parts = p['name'].split()
                if len(name_parts) >= 2:
                    short_name = f"{name_parts[0][0]}. {name_parts[-1]}"
                else:
                    short_name = p['name']
                    
                grp = p['group']
                pos = p['position']
                
                if grp == "GK":
                    stats = {"pace":50, "shooting":15, "passing":55, "dribbling":55, "defending":15, "physical":60,
                             "gk_diving":74, "gk_handling":72, "gk_kicking":70, "gk_positioning":73, "gk_reflexes":75}
                elif grp == "Defense":
                    stats = {"pace":72, "shooting":45, "passing":65, "dribbling":65, "defending":74, "physical":75,
                             "gk_diving":0, "gk_handling":0, "gk_kicking":0, "gk_positioning":0, "gk_reflexes":0}
                elif grp == "Midfield":
                    stats = {"pace":74, "shooting":65, "passing":74, "dribbling":74, "defending":65, "physical":70,
                             "gk_diving":0, "gk_handling":0, "gk_kicking":0, "gk_positioning":0, "gk_reflexes":0}
                else:
                    stats = {"pace":80, "shooting":74, "passing":68, "dribbling":75, "defending":35, "physical":68,
                             "gk_diving":0, "gk_handling":0, "gk_kicking":0, "gk_positioning":0, "gk_reflexes":0}
                             
                print(f"  \033[93m[LIVE ROSTER MATCH MISS]\033[0m No database entry for \"{p['name']}\". Generating defaults (Group: {grp}, Position: {pos}, Overall: 74).")
                player_info = {
                    "sofifa_id": fake_id_counter,
                    "name": short_name,
                    "long_name": p['name'],
                    "position": pos,
                    "group": grp,
                    "overall": 74,
                    "age": p['age'],
                    "stats": stats
                }
            enriched_roster.append(player_info)
            
        print(f"\033[94m[LIVE ROSTER]\033[0m Roster processing complete for {team_name}. Matched: {matched_count}, Custom Generated: {generated_count}")
        return enriched_roster

    def update_squad_files(self, team_name, squad_players):
        """
        Updates the data/squads.json and data/squad_ratings.json with the new players list,
        and recalculates the team ratings.
        """
        model_dir = os.path.dirname(os.path.abspath(__file__))
        squads_path = os.path.join(os.path.dirname(model_dir), "data", "squads.json")
        ratings_path = os.path.join(os.path.dirname(model_dir), "data", "squad_ratings.json")
        
        print(f"\033[92m[DATABASE]\033[0m Saving refreshed squad files for {team_name}...")
        squads = {}
        if os.path.exists(squads_path):
            try:
                with open(squads_path, "r") as f:
                    squads = json.load(f)
            except Exception:
                pass
                
        squads[team_name] = squad_players
        
        with open(squads_path, "w") as f:
            json.dump(squads, f, indent=2)
        print(f"\033[92m[DATABASE]\033[0m Successfully updated {squads_path} with {len(squad_players)} players.")
            
        ratings = {}
        if os.path.exists(ratings_path):
            try:
                with open(ratings_path, "r") as f:
                    ratings = json.load(f)
            except Exception:
                pass
                
        new_rating = self.calculate_ratings(squad_players)
        ratings[team_name] = new_rating
        print(f"\033[92m[DATABASE]\033[0m Recalculated Ratings for {team_name}: {new_rating}")
        
        with open(ratings_path, "w") as f:
            json.dump(ratings, f, indent=2)
        print(f"\033[92m[DATABASE]\033[0m Successfully updated ratings database: {ratings_path}")

    def calculate_ratings(self, roster):
        """
        Recalculates rating statistics from squad roster using starting XI / top 11 quality.
        """
        forwards = [p for p in roster if p['group'] == 'Attack']
        midfielders = [p for p in roster if p['group'] == 'Midfield']
        defenders = [p for p in roster if p['group'] == 'Defense']
        gks = [p for p in roster if p['group'] == 'GK']

        atk_rating = sum(p['overall'] for p in forwards[:3]) / min(3, len(forwards)) if forwards else 70.0
        mid_rating = sum(p['overall'] for p in midfielders[:4]) / min(4, len(midfielders)) if midfielders else 70.0
        def_rating = sum(p['overall'] for p in defenders[:4]) / min(4, len(defenders)) if defenders else 70.0
        gk_rating = max(p['overall'] for p in gks) if gks else 70.0

        speed_players = forwards[:3] + midfielders[:4]
        speed_rating = sum(p['stats']['pace'] for p in speed_players) / len(speed_players) if speed_players else 70.0
        
        passing_players = midfielders[:4] + defenders[:4]
        passing_rating = sum(p['stats']['passing'] for p in passing_players) / len(passing_players) if passing_players else 70.0
        
        gk_save_rating = (gks[0]['stats']['gk_diving'] + gks[0]['stats']['gk_reflexes']) / 2.0 if gks else 70.0

        # Calculate overall as the average of top 11 players
        overall_top_11 = 70.0
        if roster:
            sorted_overalls = sorted([p['overall'] for p in roster], reverse=True)
            overall_top_11 = sum(sorted_overalls[:11]) / min(11, len(roster))

        return {
            "attack": round(atk_rating, 1),
            "midfield": round(mid_rating, 1),
            "defense": round(def_rating, 1),
            "goalkeeping": round(gk_rating, 1),
            "overall": round(overall_top_11, 1),
            "speed": round(speed_rating, 1),
            "passing": round(passing_rating, 1),
            "gk_save": round(gk_save_rating, 1)
        }

    def simulate_match_venue_and_weather(self, team_a, team_b):
        """
        Scrapes or looks up the match venue (stadium) for 2026 World Cup host stadiums.
        Simulates temperature, precipitation, altitude, and wind parameters based on stadium properties.
        """
        WORLD_CUP_STADIUMS = {
            "Azteca Stadium": {"city": "Mexico City", "altitude": 2240, "base_temp": 24, "rain_prob": 0.40, "dome": False},
            "Estadio BBVA": {"city": "Monterrey", "altitude": 540, "base_temp": 35, "rain_prob": 0.15, "dome": False},
            "Estadio Akron": {"city": "Guadalajara", "altitude": 1566, "base_temp": 28, "rain_prob": 0.30, "dome": False},
            "SoFi Stadium": {"city": "Los Angeles", "altitude": 30, "base_temp": 23, "rain_prob": 0.05, "dome": True},
            "MetLife Stadium": {"city": "New York/New Jersey", "altitude": 10, "base_temp": 27, "rain_prob": 0.25, "dome": False},
            "Mercedes-Benz Stadium": {"city": "Atlanta", "altitude": 320, "base_temp": 29, "rain_prob": 0.30, "dome": True},
            "Lincoln Financial Field": {"city": "Philadelphia", "altitude": 5, "base_temp": 27, "rain_prob": 0.25, "dome": False},
            "Gillette Stadium": {"city": "Boston", "altitude": 90, "base_temp": 25, "rain_prob": 0.25, "dome": False},
            "Lumen Field": {"city": "Seattle", "altitude": 10, "base_temp": 21, "rain_prob": 0.20, "dome": False},
            "Levi's Stadium": {"city": "San Francisco Bay Area", "altitude": 15, "base_temp": 22, "rain_prob": 0.05, "dome": False},
            "NRG Stadium": {"city": "Houston", "altitude": 15, "base_temp": 31, "rain_prob": 0.35, "dome": True},
            "AT&T Stadium": {"city": "Dallas", "altitude": 180, "base_temp": 33, "rain_prob": 0.20, "dome": True},
            "Arrowhead Stadium": {"city": "Kansas City", "altitude": 260, "base_temp": 29, "rain_prob": 0.30, "dome": False},
            "Hard Rock Stadium": {"city": "Miami", "altitude": 3, "base_temp": 32, "rain_prob": 0.45, "dome": False},
            "BC Place": {"city": "Vancouver", "altitude": 5, "base_temp": 21, "rain_prob": 0.20, "dome": True},
            "BMO Field": {"city": "Toronto", "altitude": 75, "base_temp": 23, "rain_prob": 0.25, "dome": False}
        }
        
        stadium_name = None
        import random
        
        # 1. Attempt to match scheduled fixtures location
        try:
            fixtures = self.get_upcoming_fixtures()
            for f in fixtures:
                if (f["team_a"] == team_a and f["team_b"] == team_b) or (f["team_a"] == team_b and f["team_b"] == team_a):
                    loc = f.get("stadium", "")
                    for name in WORLD_CUP_STADIUMS:
                        if name.lower() in loc.lower() or WORLD_CUP_STADIUMS[name]["city"].lower() in loc.lower():
                            stadium_name = name
                            break
                    if stadium_name:
                        break
        except Exception:
            pass
            
        # 2. Query search engines for location clues
        if not stadium_name:
            query = f"{team_a} vs {team_b} 2026 match stadium location venue"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
            }
            try:
                mojeek_url = "https://www.mojeek.com/search"
                response = requests.get(mojeek_url, params={"q": query}, headers=headers, timeout=4)
                if response.status_code == 200:
                    html_text = response.text.lower()
                    for name, info in WORLD_CUP_STADIUMS.items():
                        if name.lower() in html_text or info["city"].lower() in html_text:
                            stadium_name = name
                            break
            except Exception:
                pass
                
        # 3. Fallback to random World Cup stadium
        if not stadium_name:
            stadium_name = random.choice(list(WORLD_CUP_STADIUMS.keys()))
            
        stadium_info = WORLD_CUP_STADIUMS[stadium_name]
        
        # Simulate temperature
        temp = round(random.normalvariate(stadium_info["base_temp"], 2.5), 1)
        temp = max(10.0, min(42.0, temp)) # reasonable bounds
        
        if stadium_info["dome"]:
            condition = "Indoor (Roof Closed)"
            rain_val = 0.0
            wet_pitch = False
            wind = 0.0
        else:
            r = random.random()
            if r < stadium_info["rain_prob"]:
                condition = "Rainy"
                wet_pitch = True
                wind = round(random.uniform(10.0, 30.0), 1)
            elif r < stadium_info["rain_prob"] + 0.30:
                condition = "Cloudy"
                wet_pitch = False
                wind = round(random.uniform(5.0, 20.0), 1)
            else:
                condition = "Sunny" if temp >= 22.0 else "Clear"
                wet_pitch = False
                wind = round(random.uniform(2.0, 15.0), 1)
                
        print(f"\033[95m[AI VENUE/WEATHER]\033[0m Scraped/Simulated Match Venue: {stadium_name} ({stadium_info['city']}). Temp: {temp}°C, Condition: {condition}, Wet Pitch: {wet_pitch}, Altitude: {stadium_info['altitude']}m")
        return {
            "stadium": stadium_name,
            "city": stadium_info["city"],
            "altitude": stadium_info["altitude"],
            "temp": temp,
            "condition": condition,
            "wet_pitch": wet_pitch,
            "wind": wind
        }

    def scrape_recent_form(self, team_name):
        """
        Scrapes Wikipedia's recent results table for the last 5 matches,
        computes goals scored and conceded, and calculates form modifiers.
        """
        import numpy as np
        print(f"\033[95m[AI FORM SCRAPER]\033[0m Scraping recent results for {team_name}...")
        headers = {
            "User-Agent": "WorldCupPredictorApp/1.0 (contact@worldcupapp.com) Python-requests"
        }
        
        # Resolve Wikipedia page
        search_query = team_name
        if team_name == "United States":
            search_query = "United States men's national soccer team"
        else:
            search_query = f"{team_name} national football team"
            
        url = f"https://en.wikipedia.org/w/api.php?action=opensearch&search={search_query.replace(' ', '+')}&limit=1&namespace=0&format=json"
        wiki_url = None
        try:
            response = requests.get(url, headers=headers, timeout=4)
            if response.status_code == 200:
                data = response.json()
                if len(data) > 3 and data[3]:
                    wiki_url = data[3][0]
        except Exception:
            pass
            
        if not wiki_url:
            escaped_team = team_name.replace(" ", "_")
            wiki_url = f"https://en.wikipedia.org/wiki/{escaped_team}_national_football_team"
            
        parsed_results = []
        try:
            r = requests.get(wiki_url, headers=headers, timeout=5)
            if r.status_code == 200:
                html = r.text
                
                # Search for results anchors
                match = re.search(r'id="Recent_results', html)
                if not match:
                    match = re.search(r'id="Results_and_fixtures', html)
                if not match:
                    match = re.search(r'id="Fixtures', html)
                if not match:
                    match = re.search(r'id="Results', html)
                    
                start_idx = match.start() if match else 0
                tables = re.findall(r'<table[^>]*>(.*?)</table>', html[start_idx:start_idx+60000], re.DOTALL)
                
                for table in tables[:2]:
                    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', table, re.DOTALL)
                    for row in rows:
                        if "<th scope=\"col\"" in row or "colspan=" in row:
                            continue
                        cells = re.findall(r'<(td|th)[^>]*>(.*?)</\1>', row, re.DOTALL)
                        if not cells or len(cells) < 3:
                            continue
                            
                        cell_texts = [html_lib.unescape(re.sub(r'<[^>]+>', ' ', c[1]).strip()) for c in cells]
                        
                        score_match = None
                        score_idx = -1
                        for idx, text in enumerate(cell_texts):
                            m = re.search(r'\b([0-9])\s*[–\u2013-]\s*([0-9])\b', text)
                            if m:
                                score_match = (int(m.group(1)), int(m.group(2)))
                                score_idx = idx
                                break
                                
                        if not score_match:
                            continue
                            
                        home_val, away_val = score_match
                        team_name_lower = team_name.lower()
                        is_home = True
                        
                        # Find position of team_name relative to the score
                        found_before = False
                        for t in cell_texts[:score_idx]:
                            if team_name_lower in t.lower() or (team_name == "United States" and "usa" in t.lower()):
                                is_home = True
                                found_before = True
                                break
                                
                        if not found_before:
                            for t in cell_texts[score_idx+1:]:
                                if team_name_lower in t.lower() or (team_name == "United States" and "usa" in t.lower()):
                                    is_home = False
                                    break
                                    
                        scored = home_val if is_home else away_val
                        conceded = away_val if is_home else home_val
                        
                        parsed_results.append({
                            "scored": scored,
                            "conceded": conceded,
                            "is_home": is_home,
                            "score_str": f"{scored}-{conceded}"
                        })
                        if len(parsed_results) >= 5:
                            break
                    if len(parsed_results) >= 5:
                        break
        except Exception as e:
            print(f"\033[91m[AI FORM SCRAPER ERROR]\033[0m Failed to parse Wikipedia results for {team_name}: {e}")
            
        if not parsed_results:
            print(f"\033[95m[AI FORM SCRAPER]\033[0m No matches found. Using baseline form for {team_name}.")
            return {"avg_scored": 1.3, "avg_conceded": 1.3, "atk_mult": 1.0, "def_mult": 1.0, "recent": []}
            
        avg_scored = sum(r["scored"] for r in parsed_results) / len(parsed_results)
        avg_conceded = sum(r["conceded"] for r in parsed_results) / len(parsed_results)
        
        # Calculate modifiers relative to baseline 1.3 expected goals
        atk_mult = float(np.clip(1.0 + (avg_scored - 1.3) * 0.1, 0.85, 1.15))
        def_mult = float(np.clip(1.0 + (avg_conceded - 1.3) * 0.1, 0.85, 1.15))
        
        print(f"\033[95m[AI FORM SCRAPER]\033[0m Form parsed: Scored={avg_scored:.2f} (x{atk_mult:.2f}), Conceded={avg_conceded:.2f} (x{def_mult:.2f}). Scores: {[r['score_str'] for r in parsed_results]}")
        return {
            "avg_scored": round(avg_scored, 2),
            "avg_conceded": round(avg_conceded, 2),
            "atk_mult": round(atk_mult, 3),
            "def_mult": round(def_mult, 3),
            "recent": [r['score_str'] for r in parsed_results]
        }

    def scrape_h2h_record(self, team_a, team_b):
        """
        Scrapes search engine snippets and H2H portals to find historical match record:
        wins, losses, and draws between team_a and team_b.
        """
        print(f"\033[95m[AI H2H SCRAPER]\033[0m Scanning historical head-to-head for {team_a} vs {team_b}...")
        query = f"{team_a} vs {team_b} head to head football record matches wins draws"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
        }
        
        combined_text = ""
        try:
            ddg_url = "https://lite.duckduckgo.com/lite/"
            res_ddg = requests.post(ddg_url, data={"q": query}, headers=headers, timeout=5)
            if res_ddg.status_code == 200:
                combined_text += " " + res_ddg.text
        except Exception as e:
            print(f"H2H DDG error: {e}")
            
        try:
            mojeek_url = "https://www.mojeek.com/search"
            res_mojeek = requests.get(mojeek_url, params={"q": query}, headers=headers, timeout=5)
            if res_mojeek.status_code == 200:
                combined_text += " " + res_mojeek.text
        except Exception as e:
            print(f"H2H Mojeek error: {e}")

        clean_text = re.sub(r'<[^>]+>', ' ', combined_text)
        clean_text = html_lib.unescape(clean_text)
        text_lower = clean_text.lower()
        
        team_a_l = team_a.lower()
        team_b_l = team_b.lower()
        
        wins_a = 0
        wins_b = 0
        draws = 0
        matches_played = 0

        patterns_a = [
            rf"{team_a_l}\s+(?:won|has won|wins|victories)\s*(?:in)?\s*(\d+)",
            rf"(\d+)\s*(?:wins|victories|won)\s*(?:for|by)?\s*{team_a_l}",
        ]
        patterns_b = [
            rf"{team_b_l}\s+(?:won|has won|wins|victories)\s*(?:in)?\s*(\d+)",
            rf"(\d+)\s*(?:wins|victories|won)\s*(?:for|by)?\s*{team_b_l}",
        ]
        patterns_draws = [
            r"(\d+)\s*(?:draws|drew|drawn|stalemates)",
            r"(?:draws|drew|drawn|stalemates)\s*[:\-]?\s*(\d+)",
        ]
        patterns_total = [
            r"(\d+)\s*(?:matches|meetings|games|played)",
            r"(?:matches|meetings|games|played)\s*[:\-]?\s*(\d+)",
        ]
        
        for pat in patterns_a:
            m = re.search(pat, text_lower)
            if m:
                wins_a = int(m.group(1))
                break
                
        for pat in patterns_b:
            m = re.search(pat, text_lower)
            if m:
                wins_b = int(m.group(1))
                break
                
        for pat in patterns_draws:
            m = re.search(pat, text_lower)
            if m:
                draws = int(m.group(1))
                break
                
        for pat in patterns_total:
            m = re.search(pat, text_lower)
            if m:
                matches_played = int(m.group(1))
                break
                
        table_pat = re.findall(rf"(?:played|meetings|matches)\s*[:\-]?\s*(\d+).*?{team_a_l}\s*[:\-]?\s*(\d+).*?{team_b_l}\s*[:\-]?\s*(\d+)", text_lower, re.DOTALL)
        if table_pat:
            matches_played = int(table_pat[0][0])
            wins_a = int(table_pat[0][1])
            wins_b = int(table_pat[0][2])
            draws = max(0, matches_played - wins_a - wins_b)

        if wins_a == 0 and wins_b == 0 and draws == 0:
            print(f"\033[95m[AI H2H SCRAPER]\033[0m No clear H2H numbers parsed. Using clean slate.")
            return {"team_a_wins": 0, "team_b_wins": 0, "draws": 0, "total": 0}
            
        if matches_played == 0:
            matches_played = wins_a + wins_b + draws
            
        print(f"\033[95m[AI H2H SCRAPER]\033[0m Parsed H2H: {team_a} wins: {wins_a}, {team_b} wins: {wins_b}, draws: {draws} (Total meetings: {matches_played})")
        return {
            "team_a_wins": wins_a,
            "team_b_wins": wins_b,
            "draws": draws,
            "total": matches_played
        }

    def scrape_bookmaker_odds(self, team_a, team_b):
        """
        Scrapes betting sites and odds portal snippets to find current decimal odds (1X2).
        Converts them to implied probabilities.
        """
        print(f"\033[95m[AI ODDS SCRAPER]\033[0m Scanning bookmaker consensus odds for {team_a} vs {team_b}...")
        query = f"{team_a} vs {team_b} match betting odds 1x2 decimal"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
        }
        
        combined_text = ""
        try:
            ddg_url = "https://lite.duckduckgo.com/lite/"
            res_ddg = requests.post(ddg_url, data={"q": query}, headers=headers, timeout=5)
            if res_ddg.status_code == 200:
                combined_text += " " + res_ddg.text
        except Exception as e:
            print(f"Odds DDG error: {e}")
            
        try:
            mojeek_url = "https://www.mojeek.com/search"
            res_mojeek = requests.get(mojeek_url, params={"q": query}, headers=headers, timeout=5)
            if res_mojeek.status_code == 200:
                combined_text += " " + res_mojeek.text
        except Exception as e:
            print(f"Odds Mojeek error: {e}")

        clean_text = re.sub(r'<[^>]+>', ' ', combined_text)
        clean_text = html_lib.unescape(clean_text)
        text_lower = clean_text.lower()
        
        odds_seq = re.findall(r'\b([1-9]\.\d{1,2}|[1-2]\d\.\d{1,2})\s*[/|,\s-]\s*([1-9]\.\d{1,2}|[1-2]\d\.\d{1,2})\s*[/|,\s-]\s*([1-9]\.\d{1,2}|[1-2]\d\.\d{1,2})\b', text_lower)
        
        home_odds = None
        draw_odds = None
        away_odds = None
        
        for seq in odds_seq:
            o1, o2, o3 = float(seq[0]), float(seq[1]), float(seq[2])
            if 1.05 <= o1 <= 25.0 and 1.5 <= o2 <= 15.0 and 1.05 <= o3 <= 25.0:
                home_odds = o1
                draw_odds = o2
                away_odds = o3
                break
                
        if not home_odds:
            team_a_l = team_a.lower()
            team_b_l = team_b.lower()
            pat_a = rf"{team_a_l}.*?\b([1-9]\.\d{{1,2}})\b"
            pat_b = rf"{team_b_l}.*?\b([1-9]\.\d{{1,2}})\b"
            pat_draw = r"draw.*?\b([2-9]\.\d{1,2})\b"
            
            ma = re.search(pat_a, text_lower)
            mb = re.search(pat_b, text_lower)
            mdraw = re.search(pat_draw, text_lower)
            
            if ma and mb and mdraw:
                home_odds = float(ma.group(1))
                away_odds = float(mb.group(1))
                draw_odds = float(mdraw.group(1))

        if home_odds and draw_odds and away_odds:
            p_home = 1.0 / home_odds
            p_draw = 1.0 / draw_odds
            p_away = 1.0 / away_odds
            
            total = p_home + p_draw + p_away
            prob_home = round(p_home / total, 4)
            prob_draw = round(p_draw / total, 4)
            prob_away = round(p_away / total, 4)
            
            print(f"\033[95m[AI ODDS SCRAPER]\033[0m Consensus Odds: Home {home_odds}, Draw {draw_odds}, Away {away_odds}")
            print(f"\033[95m[AI ODDS SCRAPER]\033[0m Implied Probabilities: Home {prob_home:.2%}, Draw {prob_draw:.2%}, Away {prob_away:.2%}")
            
            return {
                "home_odds": home_odds,
                "draw_odds": draw_odds,
                "away_odds": away_odds,
                "prob_home": prob_home,
                "prob_draw": prob_draw,
                "prob_away": prob_away
            }
            
        print(f"\033[95m[AI ODDS SCRAPER]\033[0m No consensus betting odds parsed. Using clean slate.")
        return None
