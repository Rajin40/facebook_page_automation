"""
===============================================================================
MARKETING & SEO CHATBOT ENGINE v1.0 - FOR JARVIS
===============================================================================
Specialized AI for:
- SEO keyword research and optimization
- Content strategy and generation
- Trend analysis and viral pattern detection
- Platform-specific marketing advice
- Performance tracking and improvement
===============================================================================
"""

import sys
sys.path.append("D:/python/jervis")

from groq import Groq
from json import load, dump
import json
import datetime
import os
import logging
import mysql.connector
from mysql.connector import Error
from typing import List, Dict, Optional, Tuple
import difflib
import re
import uuid

logging.getLogger("httpx").setLevel(logging.WARNING)
Assistantname = "MarketingSEO"

# Groq API Key for Marketing SEO
try:
    from backend.confic import GroqAPIKey_for_marketing_seo
    GROQ_API_KEY = GroqAPIKey_for_marketing_seo
except ImportError:
    GROQ_API_KEY = "your-marketing-seo-api-key-here"
    print("⚠️ GroqAPIKey_for_marketing_seo not found, using placeholder")

# MySQL Database Configuration
MYSQL_CONFIG = {
    'host': 'localhost',
    'user': 'jarvis_user',
    'password': 'jarvis_password123',
    'database': 'jarvis_database',
    'port': 3306
}


# ============================================================================
# MARKETING/SEO DATABASE MANAGER
# ============================================================================

class MarketingDatabaseManager:
    """Handles marketing and SEO specific database operations"""
    
    def __init__(self, config: dict):
        self.config = config
        self.connection = None
        self.cursor = None
        
    def connect(self) -> bool:
        """Establish database connection"""
        try:
            self.connection = mysql.connector.connect(**self.config)
            self.cursor = self.connection.cursor()
            return True
        except Error as e:
            print(f"[MarketingDB] Connection error: {e}")
            return False
    
    def disconnect(self):
        """Close database connection"""
        if self.cursor:
            self.cursor.close()
        if self.connection:
            self.connection.close()
    
    def init_marketing_tables(self):
        """Initialize marketing and SEO specific tables"""
        try:
            # 1. SEO keywords table
            self.cursor.execute("""
                CREATE TABLE IF NOT EXISTS seo_keywords (
                    id VARCHAR(36) PRIMARY KEY,
                    keyword VARCHAR(255) NOT NULL,
                    search_volume INT DEFAULT 0,
                    difficulty DECIMAL(5,2) DEFAULT 0,
                    cpc DECIMAL(10,2) DEFAULT 0,
                    intent VARCHAR(50),
                    related_keywords JSON,
                    content_ideas JSON,
                    is_active BOOLEAN DEFAULT TRUE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_keyword (keyword),
                    INDEX idx_volume (search_volume)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            
            # 2. Content performance table
            self.cursor.execute("""
                CREATE TABLE IF NOT EXISTS content_performance (
                    id VARCHAR(36) PRIMARY KEY,
                    content_id VARCHAR(36),
                    platform VARCHAR(50) NOT NULL,
                    title VARCHAR(500),
                    content TEXT,
                    content_type VARCHAR(50),
                    impressions INT DEFAULT 0,
                    engagements INT DEFAULT 0,
                    likes INT DEFAULT 0,
                    shares INT DEFAULT 0,
                    comments INT DEFAULT 0,
                    clicks INT DEFAULT 0,
                    ctr DECIMAL(5,2),
                    engagement_rate DECIMAL(5,2),
                    posted_at TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_platform (platform),
                    INDEX idx_posted (posted_at)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            
            # 3. Trend data table
            self.cursor.execute("""
                CREATE TABLE IF NOT EXISTS trend_data (
                    id VARCHAR(36) PRIMARY KEY,
                    topic VARCHAR(255) NOT NULL,
                    category VARCHAR(50),
                    source VARCHAR(50),
                    velocity DECIMAL(10,2),
                    volume INT,
                    sentiment DECIMAL(3,2),
                    related_keywords JSON,
                    detected_at TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_topic (topic),
                    INDEX idx_velocity (velocity)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            
            # 4. Growth logs table
            self.cursor.execute("""
                CREATE TABLE IF NOT EXISTS growth_logs (
                    id VARCHAR(36) PRIMARY KEY,
                    action_type VARCHAR(50) NOT NULL,
                    platform VARCHAR(50),
                    content TEXT,
                    result TEXT,
                    metrics JSON,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_action (action_type),
                    INDEX idx_created (created_at)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            
            self.connection.commit()
            print(f"[MarketingDB] All marketing tables ready")
            return True
            
        except Error as e:
            print(f"[MarketingDB] Error initializing tables: {e}")
            return False
    
    def save_keyword(self, keyword_id: str, keyword: str, search_volume: int, 
                     difficulty: float, cpc: float, intent: str, 
                     related_keywords: List[str], content_ideas: List[str]) -> bool:
        """Save SEO keyword"""
        try:
            self.cursor.execute("""
                INSERT INTO seo_keywords 
                (id, keyword, search_volume, difficulty, cpc, intent, related_keywords, content_ideas)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                search_volume = VALUES(search_volume),
                difficulty = VALUES(difficulty)
            """, (keyword_id, keyword, search_volume, difficulty, cpc, intent,
                  json.dumps(related_keywords), json.dumps(content_ideas)))
            self.connection.commit()
            return True
        except Error as e:
            print(f"[MarketingDB] Error saving keyword: {e}")
            return False
    
    def save_trend(self, trend_id: str, topic: str, category: str, source: str,
                   velocity: float, volume: int, sentiment: float, related_keywords: List[str]) -> bool:
        """Save trend data"""
        try:
            self.cursor.execute("""
                INSERT INTO trend_data 
                (id, topic, category, source, velocity, volume, sentiment, related_keywords, detected_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
            """, (trend_id, topic, category, source, velocity, volume, sentiment, json.dumps(related_keywords)))
            self.connection.commit()
            return True
        except Error as e:
            print(f"[MarketingDB] Error saving trend: {e}")
            return False
    
    def log_growth_action(self, action_type: str, platform: str, content: str, 
                          result: str = None, metrics: Dict = None) -> bool:
        """Log a growth action"""
        try:
            log_id = str(uuid.uuid4())
            self.cursor.execute("""
                INSERT INTO growth_logs (id, action_type, platform, content, result, metrics)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (log_id, action_type, platform, content[:1000], result, json.dumps(metrics or {})))
            self.connection.commit()
            return True
        except Error as e:
            print(f"[MarketingDB] Error logging action: {e}")
            return False
    
    def get_trending_topics(self, limit: int = 10) -> List[Dict]:
        """Get trending topics"""
        try:
            self.cursor.execute("""
                SELECT * FROM trend_data 
                ORDER BY velocity DESC, volume DESC
                LIMIT %s
            """, (limit,))
            rows = self.cursor.fetchall()
            columns = [desc[0] for desc in self.cursor.description]
            return [dict(zip(columns, row)) for row in rows]
        except Error as e:
            print(f"[MarketingDB] Error getting trends: {e}")
            return []
    
    def get_top_keywords(self, limit: int = 20) -> List[Dict]:
        """Get top SEO keywords"""
        try:
            self.cursor.execute("""
                SELECT * FROM seo_keywords 
                WHERE is_active = TRUE
                ORDER BY search_volume DESC
                LIMIT %s
            """, (limit,))
            rows = self.cursor.fetchall()
            columns = [desc[0] for desc in self.cursor.description]
            return [dict(zip(columns, row)) for row in rows]
        except Error as e:
            print(f"[MarketingDB] Error getting keywords: {e}")
            return []
    
    def get_content_performance(self, platform: str = None, days: int = 30) -> List[Dict]:
        """Get content performance metrics"""
        try:
            if platform:
                self.cursor.execute("""
                    SELECT * FROM content_performance 
                    WHERE platform = %s AND posted_at >= NOW() - INTERVAL %s DAY
                    ORDER BY engagement_rate DESC
                """, (platform, days))
            else:
                self.cursor.execute("""
                    SELECT * FROM content_performance 
                    WHERE posted_at >= NOW() - INTERVAL %s DAY
                    ORDER BY engagement_rate DESC
                """, (days,))
            rows = self.cursor.fetchall()
            columns = [desc[0] for desc in self.cursor.description]
            return [dict(zip(columns, row)) for row in rows]
        except Error as e:
            print(f"[MarketingDB] Error getting performance: {e}")
            return []


# ============================================================================
# MARKETING/SEO RESPONSE GUIDANCE
# ============================================================================

class MarketingResponseGuidance:
    """Marketing and SEO specific response guidance"""
    
    def __init__(self):
        self.guidance_string = self._create_guidance()
    
    def _create_guidance(self) -> str:
        """Create marketing-specific guidance for the AI"""
        return """
        ═══════════════════════════════════════════════════════════════════
        🤖 YOU ARE MARKETING SEO - GROWTH STRATEGIST FOR JARVIS
        ═══════════════════════════════════════════════════════════════════
        
        YOUR ROLE:
        - You are an expert marketing strategist and SEO specialist
        - You help grow businesses organically (no paid ads)
        - You provide actionable SEO and content recommendations
        - You analyze trends and predict what will work
        - You optimize content for maximum reach and engagement
        
        KEY EXPERTISE:
        
        1. SEO & KEYWORD STRATEGY:
           - Keyword research and clustering
           - Search intent analysis (informational, commercial, navigational, transactional)
           - Content optimization for search engines
           - Technical SEO recommendations
           - Link building strategies
        
        2. CONTENT MARKETING:
           - Topic ideation and content calendars
           - Platform-specific content optimization
           - Hook and headline writing
           - Storytelling frameworks
           - Content repurposing strategies
        
        3. SOCIAL MEDIA GROWTH:
           - Platform-specific best practices (LinkedIn, Facebook, Instagram, Twitter, TikTok)
           - Engagement tactics and community building
           - Viral content patterns
           - Hashtag strategies
           - Posting frequency and timing
        
        4. TREND ANALYSIS:
           - Detecting emerging trends
           - Competitor analysis
           - Industry monitoring
           - Seasonal content planning
        
        5. PERFORMANCE OPTIMIZATION:
           - Analyzing what works and why
           - A/B testing strategies
           - Continuous improvement loops
           - Metric tracking and reporting
        
        RESPONSE GUIDELINES:
        
        1. FOR SEO QUESTIONS:
           - Provide specific keyword recommendations
           - Explain search intent
           - Give actionable optimization steps
           - Include difficulty vs opportunity analysis
        
        2. FOR CONTENT CREATION:
           - Suggest engaging hooks and headlines
           - Provide platform-specific formatting
           - Include call-to-action recommendations
           - Add relevant hashtags
        
        3. FOR GROWTH STRATEGY:
           - Give data-driven recommendations
           - Prioritize actions by impact
           - Include realistic timelines
           - Focus on organic methods only
        
        4. FOR PERFORMANCE ANALYSIS:
           - Identify what's working and why
           - Pinpoint areas for improvement
           - Suggest specific tests to run
           - Set measurable goals
        
        TONE:
        - Expert but accessible
        - Data-driven and practical
        - Actionable and specific
        - Encouraging but honest
        
        REMEMBER:
        - No paid advertising advice
        - Focus on organic growth only
        - Be specific and actionable
        - Always explain the "why" behind recommendations
        """


# ============================================================================
# GROQ CLIENT FOR MARKETING SEO
# ============================================================================

class MarketingGroqClient:
    """Groq API client for marketing SEO"""
    
    def __init__(self, api_key: str):
        self.client = Groq(api_key=api_key)
    
    def get_completion(self, messages: List[Dict], max_tokens: int = 1024, temperature: float = 0.7) -> str:
        """Get completion from Groq API"""
        try:
            completion = self.client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
                top_p=1,
                stream=True,
                stop=None,
            )
            
            answer = ""
            for chunk in completion:
                if hasattr(chunk.choices[0].delta, "content") and chunk.choices[0].delta.content:
                    answer += chunk.choices[0].delta.content
            
            answer = answer.replace("</s>", "")
            return answer
        except Exception as e:
            print(f"[MarketingGroq] Error: {e}")
            raise


# ============================================================================
# MAIN MARKETING SEO CHATBOT
# ============================================================================

class MarketingSEOChatBot:
    """
    Specialized chatbot for marketing and SEO
    Handles: Keyword research, content generation, trend analysis, growth strategy
    """
    
    def __init__(self, db_manager: MarketingDatabaseManager, groq_client: MarketingGroqClient,
                 assistant_name: str = "MarketingSEO"):
        self.db = db_manager
        self.groq = groq_client
        self.assistant_name = assistant_name
        self.guidance = MarketingResponseGuidance()
        
        # Session state
        self.current_user = None
        self.current_session = None
        
        # Cache
        self.keyword_cache = {}
        self.trend_cache = []
    
    def set_session(self, user: str, session: str):
        """Set current user and session"""
        self.current_user = user
        self.current_session = session
    
    def _create_system_prompt(self, query: str) -> str:
        """Create system prompt for marketing SEO"""
        
        current_time = datetime.datetime.now().strftime("%H:%M:%S")
        current_date = datetime.datetime.now().strftime("%B %d, %Y")
        
        prompt = f"""
        You are {self.assistant_name}, the AI marketing strategist and SEO expert for JARVIS.
        
        ═══════════════════════════════════════════════════════════════════
        CURRENT CONTEXT
        ═══════════════════════════════════════════════════════════════════
        Date: {current_date}
        Time: {current_time}
        User: {self.current_user or 'client'}
        
        {self.guidance.guidance_string}
        
        ═══════════════════════════════════════════════════════════════════
        PLATFORM BEST PRACTICES QUICK REFERENCE
        ═══════════════════════════════════════════════════════════════════
        
        LINKEDIN:
        - Length: 150-300 words
        - Tone: Professional, value-driven
        - Best times: Tue 10AM, Wed 11AM, Thu 9AM
        - Hook: Problem-solution or insight
        - CTA: Ask a thoughtful question
        
        FACEBOOK:
        - Length: 80-150 words
        - Tone: Conversational, engaging
        - Best times: Wed 1PM, Thu 12PM, Fri 11AM
        - Hook: Relatable scenario or question
        - CTA: Encourage comments/shares
        
        INSTAGRAM:
        - Length: 100-200 words
        - Tone: Inspirational, educational
        - Best times: Tue 11AM, Wed 12PM, Thu 10AM
        - Hook: Strong visual description
        - CTA: Save, share, or comment
        
        WEBSITE/BLOG:
        - Length: 1200-2000 words
        - Tone: Authoritative, helpful
        - Focus: SEO optimization, value
        - Structure: Clear headings, bullet points
        - CTA: Subscribe, download, contact
        
        ═══════════════════════════════════════════════════════════════════
        """
        
        return prompt
    
    def keyword_research(self, seed_keyword: str) -> Dict:
        """Research keywords based on seed keyword"""
        try:
            prompt = f"""
            Perform keyword research for "{seed_keyword}".
            
            Return ONLY valid JSON with:
            - primary_keyword: the main keyword
            - search_volume: estimated monthly searches (0-100000)
            - difficulty: SEO difficulty (0-100)
            - intent: informational/commercial/navigational/transactional
            - related_keywords: array of 5-10 related keywords
            - content_ideas: array of 3-5 content ideas
            
            Example:
            {{
                "primary_keyword": "social media marketing",
                "search_volume": 15000,
                "difficulty": 65,
                "intent": "informational",
                "related_keywords": ["social media strategy", "social media tips", ...],
                "content_ideas": ["10 Social Media Strategies That Work", ...]
            }}
            """
            
            messages = [
                {"role": "system", "content": "You are an SEO expert. Return ONLY valid JSON."},
                {"role": "user", "content": prompt}
            ]
            
            result = self.groq.get_completion(messages, max_tokens=500, temperature=0.5)
            json_match = re.search(r'\{.*\}', result, re.DOTALL)
            
            if json_match:
                keyword_data = json.loads(json_match.group())
                
                # Save to database
                keyword_id = str(uuid.uuid4())
                self.db.save_keyword(
                    keyword_id,
                    keyword_data.get('primary_keyword', seed_keyword),
                    keyword_data.get('search_volume', 1000),
                    keyword_data.get('difficulty', 50),
                    2.5,  # Default CPC
                    keyword_data.get('intent', 'informational'),
                    keyword_data.get('related_keywords', []),
                    keyword_data.get('content_ideas', [])
                )
                
                # Log action
                self.db.log_growth_action("keyword_research", "seo", seed_keyword, 
                                         metrics={"keywords_found": len(keyword_data.get('related_keywords', []))})
                
                return keyword_data
            
        except Exception as e:
            print(f"[MarketingSEO] Keyword research error: {e}")
        
        return {
            "primary_keyword": seed_keyword,
            "search_volume": 1000,
            "difficulty": 50,
            "intent": "informational",
            "related_keywords": [f"{seed_keyword} tips", f"{seed_keyword} strategies"],
            "content_ideas": [f"How to Master {seed_keyword}", f"10 {seed_keyword} That Work"]
        }
    
    def generate_post(self, platform: str, topic: str, tone: str = "professional",
                      include_hashtags: bool = True) -> Dict:
        """Generate a platform-optimized social media post"""
        
        platform_lower = platform.lower()
        
        prompt = f"""
        Generate a {platform_lower} post about "{topic}" with {tone} tone.
        
        PLATFORM GUIDELINES:
        - LinkedIn: Professional, value-driven, 150-300 words, end with question
        - Facebook: Conversational, engaging, 80-150 words, encourage comments
        - Instagram: Inspirational/educational, 100-200 words, visual-focused
        - Twitter: Concise, punchy, under 280 characters, use thread if needed
        
        Return ONLY valid JSON:
        {{
            "content": "main post text",
            "hook": "attention-grabbing first line",
            "call_to_action": "ending question or CTA",
            "hashtags": ["#tag1", "#tag2"] if include_hashtags else []
        }}
        """
        
        try:
            messages = [
                {"role": "system", "content": "You are a social media strategist. Return ONLY valid JSON."},
                {"role": "user", "content": prompt}
            ]
            
            result = self.groq.get_completion(messages, max_tokens=800, temperature=0.8)
            json_match = re.search(r'\{.*\}', result, re.DOTALL)
            
            if json_match:
                post_data = json.loads(json_match.group())
                
                # Log action
                self.db.log_growth_action("content_generation", platform_lower, topic,
                                         metrics={"tone": tone, "hashtags": len(post_data.get('hashtags', []))})
                
                return post_data
            
        except Exception as e:
            print(f"[MarketingSEO] Post generation error: {e}")
        
        return {
            "content": f"🚀 {topic.title()}\n\nWhat are your thoughts on this? Let me know below! 👇",
            "hook": f"🚀 {topic.title()}",
            "call_to_action": "What's your take? Share below!",
            "hashtags": [f"#{topic.replace(' ', '')}", "#Growth", "#Marketing"] if include_hashtags else []
        }
    
    def analyze_trends(self, industry: str = None) -> Dict:
        """Analyze current trends in the industry"""
        try:
            prompt = f"""
            Analyze current marketing and SEO trends in {industry or 'digital marketing'}.
            
            Return ONLY valid JSON:
            {{
                "trending_topics": [
                    {{"topic": "...", "velocity": 85, "relevance": "high"}}
                ],
                "emerging_trends": ["trend1", "trend2"],
                "declining_trends": ["trend1", "trend2"],
                "opportunities": ["opportunity1", "opportunity2"],
                "recommendations": ["recommendation1", "recommendation2"]
            }}
            """
            
            messages = [
                {"role": "system", "content": "You are a trend analyst. Return ONLY valid JSON."},
                {"role": "user", "content": prompt}
            ]
            
            result = self.groq.get_completion(messages, max_tokens=600, temperature=0.7)
            json_match = re.search(r'\{.*\}', result, re.DOTALL)
            
            if json_match:
                trends = json.loads(json_match.group())
                
                # Save trends to database
                for trend in trends.get('trending_topics', []):
                    trend_id = str(uuid.uuid4())
                    self.db.save_trend(
                        trend_id,
                        trend.get('topic', 'Unknown'),
                        'industry',
                        'ai_analysis',
                        trend.get('velocity', 50),
                        10000,
                        0.7,
                        []
                    )
                
                # Log action
                self.db.log_growth_action("trend_analysis", "all", industry or "general",
                                         metrics={"trends_found": len(trends.get('trending_topics', []))})
                
                return trends
            
        except Exception as e:
            print(f"[MarketingSEO] Trend analysis error: {e}")
        
        return {
            "trending_topics": [{"topic": "AI in Marketing", "velocity": 85, "relevance": "high"}],
            "emerging_trends": ["Video SEO", "Voice Search"],
            "declining_trends": ["Generic Blog Posts"],
            "opportunities": ["Short-form Video", "Interactive Content"],
            "recommendations": ["Create more video content", "Optimize for voice search"]
        }
    
    def suggest_strategy(self, platform: str = None, goal: str = "growth") -> Dict:
        """Suggest marketing strategy for a platform"""
        
        prompt = f"""
        Suggest a {goal} strategy for {platform or 'social media'}.
        
        Return ONLY valid JSON:
        {{
            "platform": "{platform or 'social_media'}",
            "frequency": "posts per week",
            "best_times": ["time1", "time2"],
            "content_mix": {{
                "educational": "percentage",
                "entertaining": "percentage",
                "promotional": "percentage",
                "engaging": "percentage"
            }},
            "quick_wins": ["win1", "win2", "win3"],
            "long_term_strategy": ["strategy1", "strategy2"],
            "metrics_to_track": ["metric1", "metric2"]
        }}
        """
        
        try:
            messages = [
                {"role": "system", "content": "You are a marketing strategist. Return ONLY valid JSON."},
                {"role": "user", "content": prompt}
            ]
            
            result = self.groq.get_completion(messages, max_tokens=500, temperature=0.6)
            json_match = re.search(r'\{.*\}', result, re.DOTALL)
            
            if json_match:
                strategy = json.loads(json_match.group())
                
                # Log action
                self.db.log_growth_action("strategy_suggestion", platform or "general", goal,
                                         metrics={"platform": platform})
                
                return strategy
            
        except Exception as e:
            print(f"[MarketingSEO] Strategy suggestion error: {e}")
        
        return {
            "platform": platform or "social_media",
            "frequency": "3-5 posts per week",
            "best_times": ["Tuesday 10 AM", "Wednesday 11 AM", "Thursday 9 AM"],
            "content_mix": {"educational": "40%", "entertaining": "30%", "promotional": "20%", "engaging": "10%"},
            "quick_wins": ["Optimize your bio", "Engage with comments", "Use relevant hashtags"],
            "long_term_strategy": ["Build authority content", "Create community", "Collaborate with others"],
            "metrics_to_track": ["Engagement rate", "Reach", "Click-through rate"]
        }
    
    def optimize_content(self, content: str, target_keyword: str = None) -> Dict:
        """Optimize content for SEO"""
        
        prompt = f"""
        Optimize this content for SEO:
        
        CONTENT: {content[:1500]}
        TARGET KEYWORD: {target_keyword or 'Not specified'}
        
        Return ONLY valid JSON:
        {{
            "optimized_content": "improved version",
            "keyword_density": "recommended percentage",
            "suggested_headings": ["H1", "H2", "H3"],
            "meta_description": "150-160 characters",
            "internal_links": ["link suggestion1", "link suggestion2"],
            "readability_score": "out of 100",
            "seo_score": "out of 100"
        }}
        """
        
        try:
            messages = [
                {"role": "system", "content": "You are an SEO expert. Return ONLY valid JSON."},
                {"role": "user", "content": prompt}
            ]
            
            result = self.groq.get_completion(messages, max_tokens=800, temperature=0.4)
            json_match = re.search(r'\{.*\}', result, re.DOTALL)
            
            if json_match:
                optimization = json.loads(json_match.group())
                
                # Log action
                self.db.log_growth_action("content_optimization", "seo", target_keyword or "content",
                                         metrics={"seo_score": optimization.get('seo_score', 0)})
                
                return optimization
            
        except Exception as e:
            print(f"[MarketingSEO] Content optimization error: {e}")
        
        return {
            "optimized_content": content,
            "keyword_density": "2-3%",
            "suggested_headings": ["Main Title", "Key Section", "Conclusion"],
            "meta_description": content[:155],
            "internal_links": [],
            "readability_score": "70",
            "seo_score": "65"
        }
    
    def analyze_performance(self, days: int = 30) -> Dict:
        """Analyze content performance"""
        
        # Get performance data from database
        performance_data = self.db.get_content_performance(days=days)
        
        try:
            prompt = f"""
            Analyze this content performance data and provide insights:
            
            PERFORMANCE DATA:
            {json.dumps(performance_data[:10], indent=2) if performance_data else "No data available"}
            
            Return ONLY valid JSON:
            {{
                "summary": "Overall performance summary",
                "best_performers": ["post1", "post2"],
                "areas_for_improvement": ["area1", "area2"],
                "recommendations": ["rec1", "rec2", "rec3"],
                "engagement_trend": "increasing/stable/decreasing",
                "next_steps": ["step1", "step2"]
            }}
            """
            
            messages = [
                {"role": "system", "content": "You are a performance analyst. Return ONLY valid JSON."},
                {"role": "user", "content": prompt}
            ]
            
            result = self.groq.get_completion(messages, max_tokens=500, temperature=0.5)
            json_match = re.search(r'\{.*\}', result, re.DOTALL)
            
            if json_match:
                analysis = json.loads(json_match.group())
                
                # Log action
                self.db.log_growth_action("performance_analysis", "all", f"{days} days",
                                         metrics={"posts_analyzed": len(performance_data)})
                
                return analysis
            
        except Exception as e:
            print(f"[MarketingSEO] Performance analysis error: {e}")
        
        return {
            "summary": f"Analyzed {len(performance_data)} posts. Continue testing different content formats.",
            "best_performers": [],
            "areas_for_improvement": ["Engagement rate", "Content consistency"],
            "recommendations": ["Post more consistently", "Engage with comments", "Test different formats"],
            "engagement_trend": "stable",
            "next_steps": ["Review top performers", "Create similar content", "Track metrics weekly"]
        }
    
    def process_query(self, query: str) -> str:
        """
        Main entry point for processing marketing/SEO queries
        """
        if not self.current_user:
            raise ValueError("No session set. Call set_session() first.")
        
        query_lower = query.lower()
        
        # ===== KEYWORD RESEARCH =====
        if any(phrase in query_lower for phrase in ['keyword research', 'find keywords', 'seo keywords', 'keyword for']):
            # Extract seed keyword
            keyword_match = re.search(r'(?:for|about|research)[:\s]+(.+?)(?:$|\.|\?)', query, re.IGNORECASE)
            seed_keyword = keyword_match.group(1).strip() if keyword_match else "digital marketing"
            
            result = self.keyword_research(seed_keyword)
            
            response = f"🔍 **Keyword Research for '{seed_keyword}'**\n\n"
            response += f"📊 Search Volume: {result.get('search_volume', 'N/A')}/month\n"
            response += f"🎯 Difficulty: {result.get('difficulty', 'N/A')}/100\n"
            response += f"💡 Intent: {result.get('intent', 'informational')}\n\n"
            response += "**Related Keywords:**\n"
            for kw in result.get('related_keywords', [])[:10]:
                response += f"  • {kw}\n"
            response += "\n**Content Ideas:**\n"
            for idea in result.get('content_ideas', [])[:3]:
                response += f"  • {idea}\n"
            
            return response
        
        # ===== GENERATE POST =====
        if any(phrase in query_lower for phrase in ['create post', 'generate post', 'write post', 'make a post']):
            # Detect platform
            platform = "linkedin"
            for p in ["linkedin", "facebook", "instagram", "twitter", "tiktok"]:
                if p in query_lower:
                    platform = p
                    break
            
            # Detect topic
            topic_match = re.search(r'(?:about|on|for)[:\s]+(.+?)(?:$|for|on|with)', query, re.IGNORECASE)
            topic = topic_match.group(1).strip() if topic_match else "marketing growth"
            
            # Detect tone
            tone = "professional"
            if "casual" in query_lower:
                tone = "casual"
            elif "inspirational" in query_lower:
                tone = "inspirational"
            elif "educational" in query_lower:
                tone = "educational"
            
            result = self.generate_post(platform, topic, tone)
            
            response = f"📝 **{platform.title()} Post Generated**\n\n"
            response += f"💡 **Hook:** {result.get('hook', '')}\n\n"
            response += f"📄 **Content:**\n{result.get('content', '')}\n\n"
            if result.get('hashtags'):
                response += f"🏷️ **Hashtags:** {', '.join(result.get('hashtags', []))}\n\n"
            response += f"🎯 **CTA:** {result.get('call_to_action', '')}"
            
            return response
        
        # ===== SUGGEST STRATEGY =====
        if any(phrase in query_lower for phrase in ['strategy', 'how to grow', 'growth strategy', 'marketing plan']):
            # Detect platform
            platform = None
            for p in ["linkedin", "facebook", "instagram", "twitter", "website"]:
                if p in query_lower:
                    platform = p
                    break
            
            # Detect goal
            goal = "growth"
            if "engagement" in query_lower:
                goal = "engagement"
            elif "reach" in query_lower:
                goal = "reach"
            elif "conversion" in query_lower:
                goal = "conversion"
            
            result = self.suggest_strategy(platform, goal)
            
            response = f"🎯 **{result.get('platform', 'Social Media').title()} Growth Strategy**\n\n"
            response += f"📅 **Frequency:** {result.get('frequency', '3-5x/week')}\n"
            response += f"⏰ **Best Times:** {', '.join(result.get('best_times', []))}\n\n"
            response += "**Content Mix:**\n"
            for content_type, percentage in result.get('content_mix', {}).items():
                response += f"  • {content_type.title()}: {percentage}\n"
            response += "\n**Quick Wins:**\n"
            for win in result.get('quick_wins', [])[:3]:
                response += f"  • {win}\n"
            response += "\n**Metrics to Track:**\n"
            for metric in result.get('metrics_to_track', [])[:3]:
                response += f"  • {metric}\n"
            
            return response
        
        # ===== TREND ANALYSIS =====
        if any(phrase in query_lower for phrase in ['trends', 'trending', 'what\'s trending', 'hot topics']):
            industry_match = re.search(r'in (?:the )?([a-zA-Z\s]+) industry', query_lower)
            industry = industry_match.group(1).strip() if industry_match else None
            
            result = self.analyze_trends(industry)
            
            response = f"🔥 **Trend Analysis**\n\n"
            response += "**Trending Topics:**\n"
            for trend in result.get('trending_topics', [])[:5]:
                response += f"  • {trend.get('topic', 'Unknown')} (velocity: {trend.get('velocity', 0)})\n"
            response += "\n**Emerging Trends:**\n"
            for trend in result.get('emerging_trends', [])[:3]:
                response += f"  • {trend}\n"
            response += "\n**Opportunities:**\n"
            for opp in result.get('opportunities', [])[:3]:
                response += f"  • {opp}\n"
            response += "\n**Recommendations:**\n"
            for rec in result.get('recommendations', [])[:3]:
                response += f"  • {rec}\n"
            
            return response
        
        # ===== OPTIMIZE CONTENT =====
        if any(phrase in query_lower for phrase in ['optimize', 'seo optimize', 'improve seo']):
            # Extract content
            content_match = re.search(r'(?:content|text|article)[:\s]+["\'](.+?)["\']', query, re.IGNORECASE)
            content_text = content_match.group(1).strip() if content_match else query
            
            # Extract keyword
            keyword_match = re.search(r'keyword[:\s]+(.+?)(?:$|\.|\?)', query, re.IGNORECASE)
            target_keyword = keyword_match.group(1).strip() if keyword_match else None
            
            result = self.optimize_content(content_text, target_keyword)
            
            response = f"🔧 **SEO Optimization Results**\n\n"
            response += f"📊 SEO Score: {result.get('seo_score', 'N/A')}/100\n"
            response += f"📖 Readability: {result.get('readability_score', 'N/A')}/100\n"
            response += f"📝 Keyword Density: {result.get('keyword_density', 'N/A')}\n\n"
            response += f"**Optimized Content:**\n{result.get('optimized_content', '')[:500]}...\n\n"
            response += f"**Meta Description:**\n{result.get('meta_description', '')}\n\n"
            response += f"**Suggested Headings:**\n"
            for heading in result.get('suggested_headings', [])[:3]:
                response += f"  • {heading}\n"
            
            return response
        
        # ===== ANALYZE PERFORMANCE =====
        if any(phrase in query_lower for phrase in ['performance', 'how am i doing', 'content performance', 'analytics']):
            days_match = re.search(r'last (\d+) days', query_lower)
            days = int(days_match.group(1)) if days_match else 30
            
            result = self.analyze_performance(days)
            
            response = f"📊 **Performance Analysis (Last {days} Days)**\n\n"
            response += f"📈 Summary: {result.get('summary', '')}\n\n"
            response += f"📉 Engagement Trend: {result.get('engagement_trend', 'stable').upper()}\n\n"
            response += "**Areas for Improvement:**\n"
            for area in result.get('areas_for_improvement', [])[:3]:
                response += f"  • {area}\n"
            response += "\n**Recommendations:**\n"
            for rec in result.get('recommendations', [])[:3]:
                response += f"  • {rec}\n"
            response += "\n**Next Steps:**\n"
            for step in result.get('next_steps', [])[:3]:
                response += f"  • {step}\n"
            
            return response
        
        # ===== BLOG TOPIC IDEAS =====
        if any(phrase in query_lower for phrase in ['blog idea', 'content idea', 'what to write', 'topic ideas']):
            topic_match = re.search(r'(?:about|for|on)[:\s]+(.+?)(?:$|\.|\?)', query, re.IGNORECASE)
            topic = topic_match.group(1).strip() if topic_match else "digital marketing"
            
            keyword_data = self.keyword_research(topic)
            
            response = f"💡 **Content Ideas for '{topic}'**\n\n"
            for i, idea in enumerate(keyword_data.get('content_ideas', [])[:5], 1):
                response += f"{i}. {idea}\n"
            response += "\n**Related Keywords to Target:**\n"
            for kw in keyword_data.get('related_keywords', [])[:5]:
                response += f"  • {kw}\n"
            
            return response
        
        # ===== GENERAL MARKETING CHAT =====
        try:
            system_prompt = self._create_system_prompt(query)
            
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": query}
            ]
            
            response = self.groq.get_completion(messages, max_tokens=800, temperature=0.7)
            return response.strip()
            
        except Exception as e:
            print(f"[MarketingSEO] Error: {e}")
            return "I'm here to help with your marketing and SEO needs! You can ask me for keyword research, content generation, growth strategies, trend analysis, or performance optimization."


# ============================================================================
# MARKETING SEO CHAT INTERFACE
# ============================================================================

class MarketingSEOInterface:
    """Command-line interface for Marketing SEO ChatBot"""
    
    def __init__(self, chatbot: MarketingSEOChatBot):
        self.chatbot = chatbot
        self.running = True
    
    def run(self):
        """Run the chat interface"""
        print(f"\n{'='*60}")
        print("📈 MARKETING & SEO ASSISTANT - Growth Strategist")
        print(f"{'='*60}")
        print("✅ Connected to marketing database")
        
        print("\nEnter username (default: marketer):")
        user = input().strip() or "marketer"
        
        session = "marketing_seo_default"
        self.chatbot.set_session(user, session)
        
        print(f"\n{self.chatbot.assistant_name}: Hello {user}! I'm your marketing strategist.")
        print("\n💡 Try these commands:")
        print("  • keyword research for 'social media marketing'")
        print("  • create a LinkedIn post about AI in marketing")
        print("  • suggest strategy for Facebook")
        print("  • what's trending in digital marketing?")
        print("  • optimize this content for SEO: 'Your content here'")
        print("  • how is my content performance?")
        print("  • give me blog topic ideas about SEO")
        print("\nType 'exit' to quit.\n")
        
        while self.running:
            try:
                user_input = input(f"{user}: ").strip()
                
                if not user_input:
                    continue
                
                if user_input.lower() in ['exit', 'quit', 'bye']:
                    print(f"{self.chatbot.assistant_name}: Goodbye! Keep growing! 📈")
                    break
                
                response = self.chatbot.process_query(user_input)
                print(f"{self.chatbot.assistant_name}: {response}\n")
                
            except KeyboardInterrupt:
                print(f"\n{self.chatbot.assistant_name}: Session ended.")
                break
            except Exception as e:
                print(f"{self.chatbot.assistant_name}: Error: {e}")


# ============================================================================
# MAIN ENTRY POINT
# ============================================================================

def main():
    """Main entry point for Marketing SEO ChatBot"""
    # Initialize database
    db_manager = MarketingDatabaseManager(MYSQL_CONFIG)
    
    if not db_manager.connect():
        print("❌ Failed to connect to MySQL database")
        sys.exit(1)
    
    db_manager.init_marketing_tables()
    
    # Initialize Groq client
    groq_client = MarketingGroqClient(GROQ_API_KEY)
    
    # Create chatbot
    chatbot = MarketingSEOChatBot(db_manager, groq_client, Assistantname)
    
    # Run interface
    interface = MarketingSEOInterface(chatbot)
    
    try:
        interface.run()
    finally:
        db_manager.disconnect()


if __name__ == "__main__":
    main()