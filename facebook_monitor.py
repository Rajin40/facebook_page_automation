"""
FACEBOOK PAGE MONITOR - Background Service
Periodically checks for new comments and messages, then:
1. Analyzes intent/sentiment
2. Generates human-like reply
3. AUTO-POSTS reply (no approval needed)
4. Notifies user via JARVIS about what was sent
"""
import sys
sys.path.append("D:/python/jervis")
import os
import re  # Add this with other imports at the top
import uuid
import json
import base64
import tempfile
import numpy as np
import cv2
import threading
import time
import logging
import requests
from datetime import datetime, date, timedelta
from datetime import datetime
from datetime import date
from typing import Dict, List, Optional
from backend.marketing_agent.bangla_language_engine import BanglaLanguageEngine
logger = logging.getLogger(__name__)

# ============================================================================
# NEW MODULE 1: FACEBOOK POSTER - Creates and publishes new content
# ============================================================================

import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import json
from backend.confic import FACEBOOK_USER_ACCESS_TOKEN

class FacebookPoster:
    """
    NEW MODULE: Posts content to Facebook page automatically
    Works alongside FacebookPageMonitor (which handles replies)
    """
    
    def __init__(self, business_engine, db_manager, groq_client):
        self.business_engine = business_engine
        self.db = db_manager
        self.groq = groq_client
        self.logger = logging.getLogger(f"{__name__}.FacebookPoster")
        
    def get_page_access_token(self, page_id: str, account_id: str) -> Optional[str]:
        """Get access token for posting"""
        connector = self.business_engine.connectors.get(account_id)
        if not connector:
            return None
        return connector.access_tokens.get(page_id)
    
    def post_to_facebook(self, page_id: str, account_id: str, message: str, 
                     image_url: str = None, link: str = None) -> Dict:
        """
        Post content to Facebook page
        
        Args:
            page_id: Facebook page ID
            account_id: Business account ID
            message: Post text content
            image_url: Optional image URL
            link: Optional link to attach
        
        Returns:
            Dict with post result
        """
        # ===== TRY DIRECT METHOD FIRST (WORKS!) =====
        access_token = self.get_page_access_token_direct(page_id)
        
        # ===== FALLBACK to old method if direct fails =====
        if not access_token:
            self.logger.warning("Direct token method failed, trying connector method...")
            access_token = self.get_page_access_token(page_id, account_id)
        
        if not access_token:
            self.logger.error("No access token available")
            return {'success': False, 'error': 'No access token'}
        
        url = f"https://graph.facebook.com/v18.0/{page_id}/feed"
        data = {
            'access_token': access_token,
            'message': message
        }
        
        if image_url:
            data['attached_media'] = json.dumps([{'media_fbid': image_url}])
        if link:
            data['link'] = link
        
        try:
            response = requests.post(url, data=data, timeout=30)
            if response.status_code == 200:
                result = response.json()
                self.logger.info(f"✅ Post published: {result.get('id')}")
                return {'success': True, 'post_id': result.get('id')}
            else:
                self.logger.error(f"Post failed: {response.text}")
                return {'success': False, 'error': response.text}
        except Exception as e:
            self.logger.error(f"Post error: {e}")
            return {'success': False, 'error': str(e)}
    
    def schedule_post(self, page_id: str, account_id: str, message: str, 
                  scheduled_time: datetime, post_type: str = "engagement",
                  product_id: str = None) -> str:
        """
        Schedule a post for future publishing
        """
        post_id = str(uuid.uuid4())
        
        conn = self.db._get_connection()
        if not conn:
            return None
        
        cursor = conn.cursor()
        try:
            # Remove product_id - your table doesn't have it
            cursor.execute("""
                INSERT INTO business_posts 
                (id, platform, post_type, content, posted_at)
                VALUES (%s, %s, %s, %s, %s)
            """, (post_id, 'facebook', post_type, message, scheduled_time))
            conn.commit()
            self.logger.info(f"📅 Post scheduled: {post_id} for {scheduled_time}")
            return post_id
        except Exception as e:
            self.logger.error(f"Schedule error: {e}")
            return None
        finally:
            cursor.close()
    
    def publish_scheduled_posts(self):
        """Check and publish any scheduled posts due now"""
        conn = self.db._get_connection()
        if not conn:
            return
        
        cursor = conn.cursor(dictionary=True)
        try:
            # Updated query to use posted_at for scheduled time
            cursor.execute("""
                SELECT * FROM business_posts 
                WHERE platform = 'facebook' 
                AND platform_post_id IS NULL
                AND posted_at <= NOW()
                LIMIT 10
            """)
            posts = cursor.fetchall()
            
            for post in posts:
                # Get Facebook account
                accounts = self.business_engine.get_accounts()
                facebook_accounts = [a for a in accounts if a.get('platform') == 'facebook']
                
                for account in facebook_accounts:
                    page_id = account.get('credentials', {}).get('page_id')
                    account_id = account.get('account_id')
                    
                    if page_id:
                        result = self.post_to_facebook(
                            page_id, account_id, 
                            post['content'], 
                            post.get('media_url')
                        )
                        
                        if result['success']:
                            # Update post status with platform_post_id
                            cursor.execute("""
                                UPDATE business_posts 
                                SET platform_post_id = %s
                                WHERE id = %s
                            """, (result['post_id'], post['id']))
                            conn.commit()
                            self.logger.info(f"✅ Published scheduled post: {post['id']}")
                        else:
                            self.logger.error(f"❌ Failed to publish: {post['id']}")
                                
        except Exception as e:
            self.logger.error(f"Publish scheduled error: {e}")
        finally:
            cursor.close()

    def get_page_access_token_direct(self, page_id: str) -> Optional[str]:
        """
        Get Page Access Token directly from User Token (same as working script)
        """
        from backend.confic import FACEBOOK_CONFIG
        
        # Get the USER token from config (you need to add it)
        user_token = getattr(FACEBOOK_CONFIG, 'user_access_token', None)
        
        # If not in config, try to get from environment or use the one from working script
        if not user_token:
            # Use the one that worked in your test
            user_token = "EAAiBIGZAucZC0BRJ5z1ZBFYutVZCvgdKUZCRdvR1DLzTluApL0Rr1WKnw94Om7l8kzLHwPRTnDBuH3BrXfCUL2UxZB3zChjXTtWzxPMREdZAOasXhlaOEB69Nxz2dWc2toqbUG2AZAnqshnnRwzAmRmuhtSeAVhtE3WOAecnq6p9QbgoH1G22zGMrLmCeDh1"
        
        url = f"https://graph.facebook.com/v18.0/{page_id}"
        params = {
            'access_token': user_token,
            'fields': 'access_token'
        }
        
        try:
            response = requests.get(url, params=params, timeout=30)
            if response.status_code == 200:
                page_data = response.json()
                return page_data.get('access_token')
            else:
                self.logger.error(f"Failed to get page token: {response.text}")
                return None
        except Exception as e:
            self.logger.error(f"Error getting page token: {e}")
            return None


# ============================================================================
# NEW MODULE 2: CONTENT GENERATOR - Creates engaging posts using AI
# ============================================================================

class ContentGenerator:
    """
    NEW MODULE: Generates engaging content for Facebook posts
    Uses Growth Engine and Marketing SEO ChatBot
    """
    
    def __init__(self, groq_client, growth_engine=None, marketing_seo=None):
        self.groq = groq_client
        self.growth_engine = growth_engine
        self.marketing_seo = marketing_seo
        self.logger = logging.getLogger(f"{__name__}.ContentGenerator")
    
    def generate_engagement_post(self, topic: str = None, post_type: str = "question") -> str:
        """
        Generate an engagement-focused post
        
        Args:
            topic: Specific topic (optional)
            post_type: question, poll, tip, story, motivational
        
        Returns:
            Generated post content
        """
        if self.growth_engine:
            # Use Growth Engine if available
            result = self.growth_engine.generate_content(
                platform="facebook",
                topic=topic or "daily motivation",
                tone="engaging",
                include_hashtags=True
            )
            return result.get('content', '')
        
        # Fallback to direct Groq
        prompt = f"""
        Create a Facebook post that drives HIGH ENGAGEMENT.
        
        POST TYPE: {post_type}
        TOPIC: {topic or 'personal growth and success'}
        
        REQUIREMENTS:
        - Hook in first 2 lines
        - Ask a question at the end
        - Use emojis (2-3 max)
        - Length: 80-150 words
        - Include 3-5 relevant hashtags
        
        Return ONLY the post content, no explanations.
        """
        
        messages = [
            {"role": "system", "content": "You are a social media expert. Create engaging Facebook posts."},
            {"role": "user", "content": prompt}
        ]
        
        try:
            response = self.groq.get_completion(messages, max_tokens=300, temperature=0.8)
            return response.strip()
        except Exception as e:
            self.logger.error(f"Content generation error: {e}")
            return f"💡 What's your biggest challenge with {topic or 'growth'} right now?\n\nLet me know in the comments! 👇\n\n#GrowthMindset #Success #Motivation"
    
    def generate_educational_post(self, topic: str) -> str:
        """Generate educational/value post"""
        prompt = f"""
        Create an educational Facebook post about "{topic}".
        
        FORMAT:
        - Hook: Interesting fact or question
        - Body: 3-5 valuable tips
        - CTA: Save this post or tag a friend
        
        Keep it practical and actionable.
        Return ONLY the post content.
        """
        
        messages = [
            {"role": "system", "content": "You create valuable educational content for Facebook."},
            {"role": "user", "content": prompt}
        ]
        
        try:
            response = self.groq.get_completion(messages, max_tokens=350, temperature=0.7)
            return response.strip()
        except Exception:
            return f"📚 3 {topic.upper()} Tips You Need Today:\n\n1. Start small but stay consistent\n2. Learn from failures, not just success\n3. Share your journey with others\n\nSave this for later! 🔖\n\n#{topic.replace(' ', '')} #Learning #Growth"
    
    def generate_poll_post(self, topic: str) -> str:
        """Generate poll-style post"""
        return f"🔍 QUICK POLL: {topic}\n\nOption A: Start now, perfect later\nOption B: Plan perfectly, then start\n\nWhich one are you? Comment A or B! 👇\n\n#Poll #Decision #Growth"
    
    def get_trending_topic_post(self) -> str:
        """Generate post about trending topic"""
        if self.marketing_seo:
            trends = self.marketing_seo.analyze_trends()
            trending = trends.get('trending_topics', [{}])[0].get('topic', 'digital marketing')
            return self.generate_engagement_post(topic=trending, post_type="question")
        
        return self.generate_engagement_post(post_type="question")


# ============================================================================
# NEW MODULE 3: 7-DAY GROWTH CAMPAIGN MANAGER
# ============================================================================

class GrowthCampaignManager:
    """
    NEW MODULE: Manages 7-day campaign to reach 10,000 views
    Tracks daily targets, adjusts strategy, generates reports
    """
    
    def __init__(self, db_manager, facebook_poster, content_generator):
        self.db = db_manager
        self.poster = facebook_poster
        self.content_gen = content_generator
        self.logger = logging.getLogger(f"{__name__}.GrowthCampaign")
        
        # Daily target: 10,000 / 7 = 1,429 views per day
        self.daily_target_views = 1429
        self.total_target = 10000
    
    def start_campaign(self, campaign_name: str, start_date: date = None) -> str:
        """Start a new 7-day growth campaign"""
        if start_date is None:
            start_date = date.today()
        
        end_date = start_date + timedelta(days=7)
        campaign_id = str(uuid.uuid4())
        
        conn = self.db._get_connection()
        if not conn:
            return None
        
        cursor = conn.cursor()
        try:
            # Create campaign
            cursor.execute("""
                INSERT INTO growth_campaigns 
                (id, campaign_name, start_date, end_date, target_total_views, status)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (campaign_id, campaign_name, start_date, end_date, self.total_target, 'active'))
            conn.commit()
            
            # Create daily targets for each day
            for day in range(1, 8):
                target_date = start_date + timedelta(days=day-1)
                target_id = str(uuid.uuid4())
                cursor.execute("""
                    INSERT INTO growth_targets 
                    (id, target_date, day_number, target_views, status)
                    VALUES (%s, %s, %s, %s, %s)
                """, (target_id, target_date, day, self.daily_target_views, 'pending'))
            
            conn.commit()
            self.logger.info(f"🚀 Campaign started: {campaign_name} (7 days to {self.total_target} views)")
            return campaign_id
            
        except Exception as e:
            self.logger.error(f"Campaign start error: {e}")
            return None
        finally:
            cursor.close()
    
    def get_daily_insights(self, page_id: str, account_id: str) -> Dict:
        """
        Fetch today's page insights from Facebook API
        
        Returns:
            Dict with today's views, engagements, etc.
        """
        access_token = self.poster.get_page_access_token(page_id, account_id)
        if not access_token:
            return {'views': 0, 'engagements': 0, 'error': 'No token'}
        
        today = date.today().isoformat()
        
        url = f"https://graph.facebook.com/v18.0/{page_id}/insights"
        params = {
            'access_token': access_token,
            'metric': 'page_views_total,page_post_engagements',
            'since': today,
            'until': today
        }
        
        try:
            response = requests.get(url, params=params, timeout=30)
            if response.status_code == 200:
                data = response.json()
                views = 0
                engagements = 0
                
                for metric in data.get('data', []):
                    if metric.get('name') == 'page_views_total':
                        views = metric.get('values', [{}])[0].get('value', 0)
                    elif metric.get('name') == 'page_post_engagements':
                        engagements = metric.get('values', [{}])[0].get('value', 0)
                
                return {'views': views, 'engagements': engagements}
            else:
                return {'views': 0, 'engagements': 0, 'error': response.text}
        except Exception as e:
            self.logger.error(f"Insights error: {e}")
            return {'views': 0, 'engagements': 0}
    
    def update_daily_progress(self, campaign_id: str, page_id: str, account_id: str):
        """Update today's progress in database"""
        today = date.today()
        insights = self.get_daily_insights(page_id, account_id)
        
        conn = self.db._get_connection()
        if not conn:
            return
        
        cursor = conn.cursor()
        try:
            cursor.execute("""
                UPDATE growth_targets 
                SET actual_views = %s, actual_engagements = %s,
                    status = CASE 
                        WHEN actual_views >= target_views THEN 'achieved'
                        ELSE 'failed'
                    END
                WHERE target_date = %s
            """, (insights.get('views', 0), insights.get('engagements', 0), today))
            conn.commit()
            
            # Update campaign total
            cursor.execute("""
                UPDATE growth_campaigns 
                SET actual_total_views = (
                    SELECT SUM(actual_views) FROM growth_targets 
                    WHERE target_date BETWEEN start_date AND end_date
                )
                WHERE id = %s
            """, (campaign_id,))
            conn.commit()
            
            self.logger.info(f"📊 Daily progress updated: {insights.get('views', 0)}/{self.daily_target_views} views")
            
        except Exception as e:
            self.logger.error(f"Update progress error: {e}")
        finally:
            cursor.close()
    
    def get_campaign_status(self, campaign_id: str) -> Dict:
        """Get current campaign status with progress percentage"""
        conn = self.db._get_connection()
        if not conn:
            return {}
        
        cursor = conn.cursor(dictionary=True)
        try:
            # Get campaign
            cursor.execute("SELECT * FROM growth_campaigns WHERE id = %s", (campaign_id,))
            campaign = cursor.fetchone()
            
            # Get daily targets
            cursor.execute("""
                SELECT * FROM growth_targets 
                WHERE target_date BETWEEN %s AND %s
                ORDER BY day_number
            """, (campaign['start_date'], campaign['end_date']))
            daily = cursor.fetchall()
            
            progress_percent = (campaign['actual_total_views'] / campaign['target_total_views']) * 100 if campaign['target_total_views'] > 0 else 0
            
            # Determine if on track
            days_passed = (date.today() - campaign['start_date']).days + 1
            expected_views = days_passed * self.daily_target_views
            on_track = campaign['actual_total_views'] >= expected_views
            
            return {
                'campaign': campaign,
                'daily_targets': daily,
                'progress_percent': round(progress_percent, 1),
                'on_track': on_track,
                'views_needed_today': max(0, self.daily_target_views - (daily[-1]['actual_views'] if daily else 0)),
                'days_remaining': max(0, 7 - days_passed)
            }
            
        except Exception as e:
            self.logger.error(f"Status error: {e}")
            return {}
        finally:
            cursor.close()
    
    def generate_daily_post_plan(self, campaign_status: Dict) -> List[str]:
        """
        Generate post plan for today based on campaign status
        
        Returns:
            List of post contents to publish today
        """
        posts = []
        
        if not campaign_status.get('on_track', True):
            # Behind target - need more posts
            posts.append(self.content_gen.generate_engagement_post(
                "urgent question", "question"
            ))
            posts.append(self.content_gen.generate_poll_post(
                "What's stopping you from achieving your goal?"
            ))
        
        # Always post at least 3 times
        posts.append(self.content_gen.generate_engagement_post(post_type="tip"))
        posts.append(self.content_gen.generate_educational_post("daily success habits"))
        
        if campaign_status.get('days_remaining', 7) <= 2:
            # Last 2 days - urgency posts
            posts.append(self.content_gen.generate_engagement_post(
                "Last chance to share your thoughts", "question"
            ))
        
        return posts[:5]  # Max 5 posts per day


# ============================================================================
# NEW MODULE 4: LEAD DETECTOR - Finds potential buyers in comments
# ============================================================================

class LeadDetector:
    """
    NEW MODULE: Scans comments/messages for buying intent
    Integrates with existing FacebookPageMonitor
    """
    
    def __init__(self, db_manager, groq_client):
        self.db = db_manager
        self.groq = groq_client
        self.logger = logging.getLogger(f"{__name__}.LeadDetector")
        
        # Keywords that indicate buying intent
        self.buying_keywords = [
            'price', 'cost', 'buy', 'purchase', 'order', 'shipping',
            'delivery', 'available', 'stock', 'discount', 'offer',
            'how much', 'want to buy', 'interested in', 'sell'
        ]
    
    def detect_intent(self, text: str) -> Dict:
        """
        Detect if text shows buying intent
        
        Returns:
            Dict with intent_score (0-1) and product_interest
        """
        text_lower = text.lower()
        score = 0
        matched_keywords = []
        
        for keyword in self.buying_keywords:
            if keyword in text_lower:
                score += 0.2
                matched_keywords.append(keyword)
        
        # Cap at 1.0
        score = min(1.0, score)
        
        # Try to extract product interest
        product_interest = None
        if 'product' in text_lower or 'item' in text_lower:
            # Use AI to extract product
            prompt = f"Extract the product name from this text. Return only the product name, nothing else: {text}"
            try:
                messages = [
                    {"role": "system", "content": "Extract product names from text."},
                    {"role": "user", "content": prompt}
                ]
                product_interest = self.groq.get_completion(messages, max_tokens=50, temperature=0.3)
                product_interest = product_interest.strip() if product_interest else None
            except:
                product_interest = None
        
        return {
            'intent_score': score,
            'is_buyer': score >= 0.4,
            'matched_keywords': matched_keywords,
            'product_interest': product_interest
        }
    
    def save_lead(self, customer_name: str, customer_id: str, message_text: str,
                  intent_score: float, product_interest: str = None) -> str:
        """Save a potential buyer to leads table"""
        lead_id = str(uuid.uuid4())
        
        conn = self.db._get_connection()
        if not conn:
            return None
        
        cursor = conn.cursor()
        try:
            cursor.execute("""
                INSERT INTO business_leads 
                (id, lead_type, customer_name, customer_id, message_text, 
                 intent_score, product_interest, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (lead_id, 'comment', customer_name, customer_id, message_text[:500],
                  intent_score, product_interest, 'new'))
            conn.commit()
            self.logger.info(f"🟢 Lead saved: {customer_name} (score: {intent_score})")
            return lead_id
        except Exception as e:
            self.logger.error(f"Save lead error: {e}")
            return None
        finally:
            cursor.close()
    
    def get_hot_leads(self, min_score: float = 0.6) -> List[Dict]:
        """Get leads with high buying intent"""
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT * FROM business_leads 
                WHERE intent_score >= %s AND status = 'new'
                ORDER BY intent_score DESC
                LIMIT 20
            """, (min_score,))
            return cursor.fetchall()
        except Exception as e:
            self.logger.error(f"Get hot leads error: {e}")
            return []
        finally:
            cursor.close()



    

class FacebookPageMonitor:
    """
    Background service that monitors Facebook page for:
    - New comments on posts
    - New messages in DM
    - Auto-analyzes and generates replies
    - AUTO-POSTS replies immediately
    - Notifies user about what was sent
    """
    DELIVERY_CHARGE = 70  # ← ADD THIS LINE HERE

    def __init__(self, business_engine, cognitive_modules, db_manager):
        self.business_engine = business_engine
        self.cognitive = cognitive_modules
        self.db = db_manager
        self.running = False
        self.thread = None
        self.notification_callback = None

        self.bangla_engine = BanglaLanguageEngine()
        
        # Track what we've already processed
        self.processed_comment_ids = set()
        self.processed_message_ids = set()
        
        # Store last 100 IDs to avoid reprocessing
        self.max_processed_ids = 100
        # Ensure tables exist
        self._ensure_tables_exist()  # ← ADD THIS LINE
        self.logger = logging.getLogger(f"{__name__}.FacebookPageMonitor")

        logger.info("📱 Facebook Page Monitor initialized")

        self.vision_engine = None
    def set_vision_engine(self, vision_engine):
        """Set vision engine for product detection"""
        self.vision_engine = vision_engine
        logger.info("✅ Vision engine attached for product detection")

    def set_notification_callback(self, callback):
        """Set callback to notify user (speak + show message)"""
        self.notification_callback = callback
    
    def start(self, check_interval_seconds: int = 60):
        """Start monitoring in background thread"""
        if self.running:
            return
        
        # Process existing messages first (important for startup)
        self.process_existing_messages()
        
        self.running = True
        self.thread = threading.Thread(target=self._monitor_loop, args=(check_interval_seconds,), daemon=True)
        self.thread.start()
        logger.info(f"🔍 Facebook monitor started (check every {check_interval_seconds}s)")
    
    def stop(self):
        """Stop monitoring"""
        self.running = False
        if self.thread:
            self.thread.join(timeout=5)
        logger.info("🛑 Facebook monitor stopped")
    
    def _monitor_loop(self, interval: int):
        """Main monitoring loop"""
        while self.running:
            try:
                self._check_new_comments()
                self._check_new_messages()
                
                # Clean up old processed IDs periodically
                self._cleanup_processed_ids()
                
                time.sleep(interval)
                
            except Exception as e:
                logger.error(f"Monitor loop error: {e}")
                time.sleep(interval)
    
    def _cleanup_processed_ids(self):
        """Keep only last N processed IDs to avoid memory growth"""
        if len(self.processed_comment_ids) > self.max_processed_ids:
            self.processed_comment_ids = set(list(self.processed_comment_ids)[-self.max_processed_ids:])
        if len(self.processed_message_ids) > self.max_processed_ids:
            self.processed_message_ids = set(list(self.processed_message_ids)[-self.max_processed_ids:])
    
    # ============================================================================
    # COMMENT HANDLING
    # ============================================================================
    
    def _check_new_comments(self):
        """Fetch recent comments from Facebook page"""
        try:
            accounts = self.business_engine.get_accounts()
            facebook_accounts = [a for a in accounts if a.get('platform') == 'facebook']
            
            for account in facebook_accounts:
                account_id = account.get('account_id')
                page_id = account.get('credentials', {}).get('page_id')
                
                if not page_id:
                    continue
                
                comments = self._fetch_recent_comments(page_id, account_id)
                
                for comment in comments:
                    comment_id = comment.get('id')
                    
                    if comment_id in self.processed_comment_ids:
                        continue
                    
                    self.processed_comment_ids.add(comment_id)
                    self._process_new_comment(comment, account, page_id)
                    
        except Exception as e:
            logger.error(f"Error checking comments: {e}")
    
    def _fetch_recent_comments(self, page_id: str, account_id: str) -> List[Dict]:
        """Fetch comments from Facebook Graph API - FIXED VERSION"""
        connector = self.business_engine.connectors.get(account_id)
        if not connector:
            return []
        
        access_token = connector.access_tokens.get(page_id)
        if not access_token:
            return []
        
        # Use the working approach from your test
        url = f"https://graph.facebook.com/v18.0/{page_id}/posts"
        params = {
            'access_token': access_token,
            'fields': 'id,message,created_time,comments{id,message,from,created_time}',
            'limit': 10
        }
        
        try:
            response = requests.get(url, params=params, timeout=30)
            if response.status_code == 200:
                data = response.json()
                comments = []
                
                for post in data.get('data', []):
                    post_comments = post.get('comments', {}).get('data', [])
                    for comment in post_comments:
                        created_time = comment.get('created_time')
                        if created_time:
                            try:
                                # Parse Facebook timestamp
                                comment_time = datetime.fromisoformat(created_time.replace('Z', '+00:00'))
                                # Only get comments from last 24 hours
                                if (datetime.now().timestamp() - comment_time.timestamp()) < 86400:
                                    comments.append({
                                        'id': comment.get('id'),
                                        'text': comment.get('message', ''),
                                        'from_name': comment.get('from', {}).get('name', 'Anonymous'),
                                        'from_id': comment.get('from', {}).get('id'),
                                        'post_id': post.get('id'),
                                        'created_time': created_time
                                    })
                            except Exception as e:
                                logger.debug(f"Time parse error: {e}")
                                pass
                
                logger.info(f"📊 Found {len(comments)} recent comments")
                return comments
            else:
                logger.error(f"Facebook API error: {response.status_code} - {response.text[:200]}")
                return []
                
        except Exception as e:
            logger.error(f"Error fetching comments: {e}")
            return []
    
    def _process_new_comment(self, comment: Dict, account: Dict, page_id: str):
        """Process a new comment - AUTO REPLY with lead detection"""
        
        comment_text = comment.get('text', '')
        commenter_name = comment.get('from_name', 'Someone')
        commenter_id = comment.get('from_id')
        post_id = comment.get('post_id')
        comment_id = comment.get('id')
        
        logger.info(f"📝 New comment from {commenter_name}: '{comment_text[:50]}...'")
        
        # ===== NEW: Detect buying intent =====
        if hasattr(self, 'lead_detector') and self.lead_detector:
            intent = self.lead_detector.detect_intent(comment_text)
            if intent['is_buyer']:
                self.lead_detector.save_lead(
                    commenter_name, commenter_id, comment_text,
                    intent['intent_score'], intent['product_interest']
                )
                self.logger.info(f"🟢 Potential buyer detected! Score: {intent['intent_score']}")
        # ====================================
        
        # ===== CHECK IF ALREADY REPLIED =====
        if self._is_comment_replied(comment_id):
            logger.info(f"⏭️ Already replied to comment {comment_id[:20]}..., skipping...")
            return
        # ===================================
        
        # Step 1: Analyze the comment
        try:
            analysis = self.cognitive.analyze_comment(comment_text)
        except Exception as e:
            logger.error(f"Analysis error: {e}")
            analysis = {'intent': 'general', 'sentiment': 0, 'needs_response': True}
        
        # Step 2: Generate reply
        try:
            suggested_reply = self.cognitive.generate_reply(
                comment_text, commenter_name, commenter_id
            )
        except Exception as e:
            logger.error(f"Reply generation error: {e}")
            suggested_reply = f"Thanks for your comment, {commenter_name}! We appreciate you. 😊"
        
        # Step 3: Record customer interaction
        if commenter_id:
            try:
                self.cognitive.customer_memory.record_interaction(
                    commenter_id, 'comment', comment_text, analysis.get('sentiment', 0)
                )
            except Exception as e:
                logger.error(f"Customer recording error: {e}")
        
        # Step 4: AUTO POST THE REPLY
        if suggested_reply:
            success = self._post_comment_reply(comment_id, suggested_reply, page_id, account.get('account_id'))
            
            if success:
                self._save_comment_to_db(comment, analysis, suggested_reply, account, post_id, auto_replied=True)
                self._notify_comment_replied(commenter_name, comment_text, suggested_reply, analysis)
            else:
                self._notify_failed_reply(commenter_name, comment_text, 'comment')
        else:
            self._notify_new_comment_no_reply(commenter_name, comment_text)

    def _is_comment_replied(self, comment_id: str) -> bool:
        """Check if we've already replied to this comment"""
        if not comment_id:
            return False
        
        conn = self.db._get_connection()
        if not conn:
            return False
        
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT auto_replied FROM business_comments WHERE id = %s AND auto_replied = TRUE",
                (comment_id,)
            )
            result = cursor.fetchone()
            
            # Clear unread results
            while cursor.nextset():
                pass
            
            return result is not None
        except Exception as e:
            logger.error(f"Error checking comment replied status: {e}")
            return False
        finally:
            cursor.close()
    
    def _post_comment_reply(self, comment_id: str, reply_text: str, page_id: str, account_id: str) -> bool:
        """Post reply to Facebook comment"""
        connector = self.business_engine.connectors.get(account_id)
        if not connector:
            logger.error(f"No connector for account {account_id}")
            return False
        
        access_token = connector.access_tokens.get(page_id)
        if not access_token:
            logger.error(f"No access token for page {page_id}")
            return False
        
        url = f"https://graph.facebook.com/v18.0/{comment_id}/comments"
        data = {
            'access_token': access_token,
            'message': reply_text
        }
        
        try:
            response = requests.post(url, data=data, timeout=30)
            if response.status_code == 200:
                logger.info(f"✅ Reply posted to comment {comment_id[:20]}...")
                return True
            else:
                logger.error(f"Failed to post reply: {response.text}")
                return False
        except Exception as e:
            logger.error(f"Error posting reply: {e}")
            return False
        
    
    # ============================================================================
    # NEW METHOD: FETCH MESSAGES WITH IMAGES & DETECT PRODUCTS
    # ============================================================================

    # def _fetch_messages_with_images(self, page_id: str, account_id: str) -> List[Dict]:
    #     """
    #     Fetch messages with attached images from Facebook
    #     """
    #     connector = self.business_engine.connectors.get(account_id)
    #     if not connector:
    #         return []
        
    #     access_token = connector.access_tokens.get(page_id)
    #     if not access_token:
    #         return []
        
    #     twenty_four_hours_ago = datetime.now().timestamp() - 86400
        
    #     url = f"https://graph.facebook.com/v18.0/{page_id}/conversations"
    #     params = {
    #         'access_token': access_token,
    #         'fields': 'id,messages{id,message,created_time,from,attachments{image_data,url,file_url}}',
    #         'limit': 30
    #     }
        
    #     try:
    #         response = requests.get(url, params=params, timeout=30)
    #         if response.status_code == 200:
    #             data = response.json()
    #             messages = []
                
    #             for conv in data.get('data', []):
    #                 conversation_id = conv.get('id')
    #                 conv_messages = conv.get('messages', {}).get('data', [])
                    
    #                 for msg in conv_messages:
    #                     from_data = msg.get('from', {})
                        
    #                     if from_data.get('id') != page_id:
    #                         created_time = msg.get('created_time')
    #                         if created_time:
    #                             try:
    #                                 msg_time = datetime.fromisoformat(created_time.replace('Z', '+00:00'))
                                    
    #                                 if msg_time.timestamp() >= twenty_four_hours_ago:
    #                                     # ===== FIX: Extract images from attachments =====
    #                                     attachments = msg.get('attachments', {}).get('data', [])
    #                                     image_urls = []
                                        
    #                                     for att in attachments:
    #                                         # Check if this is an image
    #                                         # Look for image_data field (most common)
    #                                         if 'image_data' in att:
    #                                             img_url = att['image_data'].get('url')
    #                                             if img_url:
    #                                                 image_urls.append(img_url)
    #                                                 print(f"   📸 Found image URL: {img_url[:80]}...")
    #                                         # Check for direct url
    #                                         elif 'url' in att and 'image' in att.get('mime_type', '').lower():
    #                                             img_url = att.get('url')
    #                                             if img_url:
    #                                                 image_urls.append(img_url)
    #                                         # Check for file_url
    #                                         elif 'file_url' in att:
    #                                             img_url = att.get('file_url')
    #                                             if img_url:
    #                                                 image_urls.append(img_url)
                                        
    #                                     # Debug: Print if message has attachments but no images detected
    #                                     if attachments and not image_urls:
    #                                         print(f"   🔍 Attachments found but no image URLs: {attachments[0].keys() if attachments else 'None'}")
                                        
    #                                     messages.append({
    #                                         'id': msg.get('id'),
    #                                         'conversation_id': conversation_id,
    #                                         'text': msg.get('message', ''),
    #                                         'from_name': from_data.get('name', 'Anonymous'),
    #                                         'from_id': from_data.get('id'),
    #                                         'created_time': created_time,
    #                                         'timestamp': msg_time.timestamp(),
    #                                         'image_urls': image_urls,
    #                                         'has_image': len(image_urls) > 0
    #                                     })
                                        
    #                             except Exception as e:
    #                                 logger.debug(f"Time parse error: {e}")
    #                                 pass
                
    #             messages.sort(key=lambda x: x.get('timestamp', 0))
    #             logger.info(f"📸 Found {len(messages)} messages, {sum(1 for m in messages if m['has_image'])} with images")
    #             return messages
    #         else:
    #             logger.error(f"Facebook API error: {response.status_code}")
    #             logger.error(f"Response: {response.text[:500]}")
    #             return []
                
    #     except Exception as e:
    #         logger.error(f"Error fetching messages with images: {e}")
    #         return []


    def _check_product_from_image(self, image_source: str) -> Dict:
        """
        Download image and check if product exists in database
        Returns dict with product info and embedding
        """
        try:
            image = None
            temp_file = None
            
            # ===== CASE 1: Base64 data URL =====
            if image_source.startswith('data:image'):
                try:
                    header, encoded = image_source.split(',', 1)
                    image_data = base64.b64decode(encoded)
                    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.jpg')
                    temp_file.write(image_data)
                    temp_file.close()
                    image = cv2.imread(temp_file.name)
                    print(f"   📸 Base64 image decoded: {len(image_data)} bytes, shape: {image.shape if image is not None else 'None'}")
                except Exception as e:
                    print(f"   ❌ Base64 decode error: {e}")
                    return {'found': False, 'error': 'Invalid base64 image', 'embedding': None}
            
            # ===== CASE 2: Local file path =====
            elif os.path.exists(image_source):
                image = cv2.imread(image_source)
                print(f"   📸 Local image loaded: {image_source}, shape: {image.shape if image is not None else 'None'}")
            
            # ===== CASE 3: URL =====
            else:
                response = requests.get(image_source, timeout=15)
                if response.status_code != 200:
                    return {'found': False, 'error': f'Failed to download image: {response.status_code}', 'embedding': None}
                image_array = np.frombuffer(response.content, np.uint8)
                image = cv2.imdecode(image_array, cv2.IMREAD_COLOR)
                print(f"   📸 URL image downloaded: {image_source[:50]}..., shape: {image.shape if image is not None else 'None'}")
            
            # Clean up temp file
            if temp_file and os.path.exists(temp_file.name):
                try:
                    os.unlink(temp_file.name)
                except:
                    pass
            
            if image is None:
                print(f"   ❌ Failed to load image")
                return {'found': False, 'error': 'Invalid image', 'embedding': None}
            
            # ===== Vision Engine Analysis =====
            if hasattr(self, 'vision_engine') and self.vision_engine:
                print(f"   🔍 Vision engine found, analyzing image...")
                
                # Get image embedding
                print(f"   📊 Extracting image embedding...")
                embedding = self.vision_engine.get_image_embedding(image)
                
                if embedding is not None:
                    # Convert embedding to list for JSON storage
                    embedding_list = embedding.tolist() if hasattr(embedding, 'tolist') else embedding
                    print(f"   ✅ Embedding extracted, shape: {embedding.shape if hasattr(embedding, 'shape') else len(embedding)}")
                    
                    # Find similar products
                    print(f"   🔎 Searching for similar products in database...")
                    similar_products = self.vision_engine.find_similar_products(image, top_k=3)
                    
                    if similar_products:
                        print(f"   📋 Found {len(similar_products)} similar products:")
                        for i, prod in enumerate(similar_products):
                            print(f"      {i+1}. ID: {prod['id']}, Name: {prod.get('name', 'Unknown')}, Similarity: {prod['similarity']:.3f}")
                        
                        if similar_products[0]['similarity'] > 0.85:
                            best_match = similar_products[0]
                            print(f"   ✅ MATCH FOUND! Product: {best_match['name']} (confidence: {best_match['similarity']:.1%})")
                            return {
                                'found': True,
                                'product_id': best_match['id'],
                                'product_name': best_match['name'],
                                'category': best_match['category'],
                                'color': best_match.get('color'),
                                'confidence': best_match['similarity'],
                                'embedding': embedding_list,  # ← Return embedding
                                'all_matches': similar_products
                            }
                        else:
                            print(f"   ⚠️ Best match similarity {similar_products[0]['similarity']:.3f} < 0.85 threshold")
                            return {
                                'found': False, 
                                'error': 'Similarity below threshold', 
                                'embedding': embedding_list,
                                'best_match': similar_products[0] if similar_products else None
                            }
                    else:
                        print(f"   ❌ No similar products found in database")
                        return {'found': False, 'error': 'No similar products', 'embedding': embedding_list}
                else:
                    print(f"   ❌ Failed to extract embedding")
                    return {'found': False, 'error': 'Failed to extract embedding', 'embedding': None}
            else:
                print(f"   ❌ Vision engine not available")
                return {'found': False, 'error': 'Vision engine not available', 'embedding': None}
            
        except Exception as e:
            print(f"   ❌ Product check error: {e}")
            import traceback
            traceback.print_exc()
            return {'found': False, 'error': str(e), 'embedding': None}


    def _process_message_with_image(self, message: Dict, account: Dict, page_id: str):
        """Process message that has images - Check product and ask about availability"""
        
        original_text = message.get('text', '')
        sender_name = message.get('from_name', 'Someone')
        sender_id = message.get('from_id')
        message_id = message.get('id')
        conversation_id = message.get('conversation_id')
        image_urls = message.get('image_urls', [])
        
        logger.info(f"📸 Message with {len(image_urls)} images from {sender_name}")
        logger.info(f"   Text: {original_text[:100]}...")
        
        # ===== STEP 1: CHECK PRODUCT FROM IMAGE (get embedding and matches) =====
        product_matches = []
        image_embedding = None
        
        for i, img_url in enumerate(image_urls):
            logger.info(f"   🔍 Checking image {i+1}/{len(image_urls)}...")
            result = self._check_product_from_image(img_url)
            
            if result.get('found'):
                # Enrich with price from database
                product_id = result.get('product_id')
                conn = self.db._get_connection()
                if conn and product_id:
                    cursor = conn.cursor(dictionary=True)
                    try:
                        cursor.execute("""
                            SELECT id, name, price, color, stock 
                            FROM products 
                            WHERE id = %s
                        """, (product_id,))
                        
                        db_product = cursor.fetchone()
                        if db_product:
                            result['product_name'] = db_product['name']
                            result['price'] = db_product['price'] or 0
                            result['color'] = db_product['color'] or ''
                            result['stock'] = db_product['stock'] or 0
                            logger.info(f"   💰 Enriched product: {result['product_name']} - Price: {result['price']} Taka")
                    except Exception as e:
                        logger.error(f"Error fetching product details: {e}")
                    finally:
                        cursor.close()
                
                product_matches.append(result)
                # Capture embedding from the result
                if result.get('embedding'):
                    image_embedding = result['embedding']
                logger.info(f"   ✅ Found product: {result['product_name']} (price: {result.get('price', 0)} Taka, confidence: {result['confidence']:.1%})")
            else:
                logger.info(f"   ❌ No product match in image {i+1}")
        
        # ===== STEP 2: SAVE TO DATABASE WITH EMBEDDING AND MATCHES =====
        message_with_data = message.copy()
        message_with_data['_embedding'] = image_embedding
        message_with_data['_product_matches'] = product_matches
        
        self._save_message_with_images_to_db(message_with_data, product_matches, account)
        logger.info(f"💾 Message {message_id[:20]} saved with embedding and {len(product_matches)} matches")
        
        # ===== STEP 3: VERIFY SAVE =====
        conn = self.db._get_connection()
        if conn:
            cursor = conn.cursor()
            try:
                cursor.execute("SELECT has_images, embedding, product_matches FROM business_messages WHERE id = %s", (message_id,))
                result = cursor.fetchone()
                if result:
                    logger.info(f"   ✅ Verification: has_images={result[0]}, embedding={'Yes' if result[1] else 'No'}, matches={'Yes' if result[2] else 'No'}")
            except Exception as e:
                logger.error(f"Verification error: {e}")
            finally:
                cursor.close()
        
        # ===== STEP 4: ANALYZE USER'S TEXT =====
        text_lower = original_text.lower()
        
        # Detect intent
        is_asking_price = any(word in text_lower for word in [
            'price', 'cost', 'koto', 'dam', 'কত', 'দাম', 'মূল্য', '多少钱'
        ])
        is_asking_available = any(word in text_lower for word in [
            'available', 'stock', 'have', 'ache', 'ase', 'আছে', 'স্টক'
        ])
        is_confirming = any(word in text_lower for word in [
            'yes', 'ji', 'ha', 'হ্যাঁ', 'জ্বি', 'want', 'need', 'buy', 'order', 'hao', 'bolen', 'বলেন', 'হ্যাঁ বলুন'
        ])
        
        logger.info(f"   🔍 Intent: price={is_asking_price}, available={is_asking_available}, confirming={is_confirming}")
        
        # ===== STEP 5: GENERATE REPLY =====
        reply = None
        
        if product_matches:
            best_product = product_matches[0]
            
            # PRICE QUERY - Give price directly
            if is_asking_price:
                product_name = best_product.get('product_name', 'পণ্যটি')
                product_price = best_product.get('price', 0)
                name = sender_name.split()[0] if ' ' in sender_name else sender_name
                
                if product_price > 0:
                    reply = f"হ্যালো {name}! 👋\n\n**{product_name}** এর দাম {int(product_price)} টাকা। আপনি কি অর্ডার করতে চান?"
                    logger.info(f"   💬 PRICE REPLY: {reply[:100]}...")
                else:
                    reply = f"হ্যালো {name}! 👋\n\n**{product_name}** টি স্টকে আছে। দাম জানতে চান?"
                    logger.info(f"   💬 PRICE NOT AVAILABLE REPLY: {reply[:100]}...")
            
            # AVAILABILITY QUERY
            elif is_asking_available:
                reply = self._generate_product_availability_reply(sender_name, best_product, original_text)
            
            # ORDER CONFIRMATION
            elif is_confirming:
                reply = self._generate_product_order_reply(sender_name, best_product, original_text)
            
            # DEFAULT - Ask if they want price
            else:
                reply = self._generate_product_confirmation_reply(sender_name, best_product, original_text)
        
        else:
            # No product match
            if original_text and len(original_text) > 5:
                reply = self._generate_no_product_with_text_reply(sender_name, original_text)
            else:
                reply = self._generate_no_product_reply(sender_name)
        
        # ===== STEP 6: SEND REPLY =====
        if reply:
            success = self._post_message_reply(sender_id, reply, page_id, account.get('account_id'))
            
            if success:
                self._update_message_with_image_reply(message_id, replied=True, reply_text=reply, product_matches=product_matches)
                self._notify_product_check_result(sender_name, original_text, reply, product_matches)
            else:
                self._notify_failed_reply(sender_name, original_text, 'message')
        else:
            logger.error(f"❌ No reply generated for message {message_id[:20]}")

    def _generate_product_confirmation_reply(self, customer_name: str, product: Dict, original_text: str) -> str:
        """
        Natural Bangla reply - When product matches but user didn't ask anything specific
        Asks if they want to know the price
        """
        # Clean customer name
        product_name = product.get('product_name', 'পণ্যটি')
        
        reply += f"হ্যাঁ স্যার, **{product_name}** টি আমাদের কাছে পণ্যটি স্টকে আছে।\n\n"
        reply += f"আপনি কি পণ্যটির দামটা জানতে চান?"
        
        return reply


    def _generate_product_availability_reply(self, customer_name: str, product: Dict, original_text: str) -> str:
        """
        Natural Bangla reply - When user asks "is this available?"
        Now includes price if available
        """
        product_name = product.get('product_name', 'পণ্যটি')
        product_price = product.get('price', 0)
        
        reply += f"হ্যাঁ স্যার, **{product_name}** টি আমাদের কাছে স্টকে আছে।\n\n"
        
        if product_price > 0:
            reply += f"দাম {int(product_price)} টাকা। আপনি কি অর্ডার করতে চান?"
        else:
            reply += f"আপনি কি পণ্যটির দামটা জানতে চান?"
        
        return reply


    def _generate_product_order_reply(self, customer_name: str, product: Dict, original_text: str) -> str:
        """
        Natural Bangla reply - When user says "ji" (yes) after price is given
        """
        name = customer_name.split()[0] if ' ' in customer_name else customer_name
        product_name = product.get('product_name', 'পণ্যটি')
        product_price = product.get('price', 0)
        
        if product_price > 0:
            reply = f"ধন্যবাদ {name}! 🎉\n\n"
            reply += f"**{product_name}** ({int(product_price)} টাকা) অর্ডার করতে নিচের তথ্য দিন:\n\n"
            reply += f"📌 আপনার পুরো নাম\n"
            reply += f"📌 ডেলিভারির ঠিকানা\n"
            reply += f"📌 ফোন নম্বর\n\n"
            reply += f"আপনি একসাথে বা আলাদাভাবে তথ্য দিতে পারেন।"
        else:
            reply = f"ধন্যবাদ {name}! 🎉\n\n"
            reply += f"**{product_name}** অর্ডার করতে নিচের তথ্য দিন:\n\n"
            reply += f"📌 আপনার পুরো নাম\n"
            reply += f"📌 ডেলিভারির ঠিকানা\n"
            reply += f"📌 ফোন নম্বর\n\n"
            reply += f"আপনি একসাথে বা আলাদাভাবে তথ্য দিতে পারেন।"
        
        return reply


    def _generate_no_product_reply(self, customer_name: str) -> str:
        """
        Natural Bangla reply - When product NOT found in database
        """
        name = customer_name.split()[0] if ' ' in customer_name else customer_name
        
        reply = f"হ্যালো {name}!\n\n"
        reply += f"না স্যার, স্টক শেষ।\n\n"
        reply += f"ছবিটি পাঠানোর জন্য ধন্যবাদ।"
        
        return reply


    def _generate_no_product_with_text_reply(self, customer_name: str, original_text: str) -> str:
        """
        Natural Bangla reply - When image doesn't match but user sent text
        """
        name = customer_name.split()[0] if ' ' in customer_name else customer_name
        
        reply = f"হ্যালো {name}!\n\n"
        reply += f"আমি ছবির প্রোডাক্টটি চিনতে পারিনি।\n\n"
        reply += f"আপনি কি প্রোডাক্টটির নাম বলতে পারবেন?"
        
        return reply


    def _update_message_product_matches(self, message_id: str, product_matches: List[Dict]):
        """Update message with product matches after analysis"""
        conn = self.db._get_connection()
        if not conn:
            return
        
        cursor = conn.cursor()
        try:
            products_json = json.dumps(product_matches) if product_matches else None
            
            cursor.execute("""
                UPDATE business_messages 
                SET product_matches = %s
                WHERE id = %s
            """, (products_json, message_id))
            
            conn.commit()
            logger.info(f"💾 Updated product matches for message {message_id[:20]}")
        except Exception as e:
            logger.error(f"Error updating product matches: {e}")
        finally:
            cursor.close()


    def _generate_product_reply(self, customer_name: str, product: Dict, original_text: str) -> str:
        """
        Generate reply when product is found in database
        """
        product_name = product.get('product_name', 'this product')
        product_color = product.get('color', '')
        confidence = product.get('confidence', 0)
        
        # Check if customer is asking about availability
        text_lower = original_text.lower()
        is_asking_available = any(word in text_lower for word in ['available', 'stock', 'have', 'price', 'cost'])
        
        if is_asking_available:
            reply = f"Hi {customer_name}! Yes, we have {product_name} in stock! "
            if product_color:
                reply += f"The color is {product_color}. "
            reply += f"Would you like me to help you with pricing or place an order? 😊"
        else:
            reply = f"Hi {customer_name}! I see you're interested in {product_name}. "
            if product_color:
                reply += f"It's available in {product_color}. "
            reply += f"What would you like to know about it? Price, features, or availability? 💬"
        
        return reply
    
    def _find_product_from_conversation_context(self, conversation_id: str, current_message: str = None) -> Optional[Dict]:
        """
        Find which product customer is asking about based on:
        1. Cached product matches from ANY previous message in conversation
        2. Image embedding from ANY previous message (no time limit)
        """
        conn = self.db._get_connection()
        if not conn:
            return None
        
        cursor = conn.cursor(dictionary=True)
        try:
            # ===== STEP 1: Check for cached product matches (MOST RELIABLE) =====
            cursor.execute("""
                SELECT id, product_matches, created_at
                FROM business_messages 
                WHERE conversation_id = %s 
                AND has_images = TRUE
                AND product_matches IS NOT NULL
                AND product_matches != ''
                ORDER BY created_at DESC
                LIMIT 1
            """, (conversation_id,))
            
            cached = cursor.fetchone()
            
            if cached and cached.get('product_matches'):
                try:
                    matches = json.loads(cached['product_matches'])
                    if matches and len(matches) > 0:
                        best_match = matches[0]
                        product_id = best_match.get('product_id')
                        
                        if product_id:
                            # Fetch complete product info from database
                            cursor.execute("""
                                SELECT id, name, price, color, stock 
                                FROM products 
                                WHERE id = %s
                            """, (product_id,))
                            db_product = cursor.fetchone()
                            
                            if db_product:
                                result = {
                                    'id': db_product['id'],
                                    'name': db_product['name'],
                                    'price': db_product['price'] or 0,
                                    'color': db_product['color'] or '',
                                    'stock': db_product['stock'] or 0,
                                    'confidence': best_match.get('confidence', 0),
                                    'from_cache': True
                                }
                                logger.info(f"✅ Found CACHED product from {cached['created_at']}: {result['name']} (price: {result['price']} Taka)")
                                return result
                except Exception as e:
                    logger.error(f"Error parsing cached matches: {e}")
            
            # ===== STEP 2: If no cache, check for ANY image with embedding (NO TIME LIMIT) =====
            cursor.execute("""
                SELECT id, embedding, created_at
                FROM business_messages 
                WHERE conversation_id = %s 
                AND has_images = TRUE
                AND embedding IS NOT NULL
                AND embedding != ''
                ORDER BY created_at DESC
                LIMIT 1
            """, (conversation_id,))
            
            image_msg = cursor.fetchone()
            
            if not image_msg or not image_msg['embedding']:
                logger.info("📸 No image with embedding found in conversation history")
                return None
            
            logger.info(f"📸 Found image from {image_msg['created_at']} (no time limit)")
            
            # Parse embedding
            try:
                image_embedding = np.array(json.loads(image_msg['embedding']))
            except Exception as e:
                logger.error(f"Error parsing embedding: {e}")
                return None
            
            # Find matching product
            cursor.execute("""
                SELECT id, name, price, color, stock, embedding
                FROM products 
                WHERE embedding IS NOT NULL
                AND embedding != ''
            """)
            products = cursor.fetchall()
            
            if not products:
                logger.info("No products with embeddings found")
                return None
            
            best_match = None
            best_similarity = 0
            
            for product in products:
                try:
                    prod_embedding = np.array(json.loads(product['embedding']))
                    similarity = np.dot(image_embedding, prod_embedding) / (np.linalg.norm(image_embedding) * np.linalg.norm(prod_embedding))
                    
                    if similarity > best_similarity and similarity > 0.70:
                        best_similarity = similarity
                        best_match = product
                except Exception as e:
                    continue
            
            if best_match:
                result = {
                    'id': best_match['id'],
                    'name': best_match['name'],
                    'price': best_match['price'] or 0,
                    'color': best_match['color'] or '',
                    'stock': best_match['stock'] or 0,
                    'confidence': best_similarity,
                    'from_cache': False
                }
                logger.info(f"✅ Found product from embedding: {result['name']} (similarity: {best_similarity:.3f}, price: {result['price']} Taka)")
                return result
            
            logger.info(f"❌ No product match found (best similarity: {best_similarity:.3f})")
            return None
            
        except Exception as e:
            logger.error(f"Error finding product: {e}")
            import traceback
            traceback.print_exc()
            return None
        finally:
            cursor.close()


    def _save_message_with_images_to_db(self, message: Dict, product_matches: List[Dict], account: Dict):
        """Save message with image URLs and image embedding (using passed embedding)"""
        conn = self.db._get_connection()
        if not conn:
            return
        
        cursor = conn.cursor()
        try:
            message_id = message.get('id')
            conversation_id = message.get('conversation_id')
            image_urls = message.get('image_urls', [])
            
            # ===== USE EMBEDDING FROM MESSAGE (already extracted) =====
            image_embedding = message.get('_embedding')
            product_matches_json = json.dumps(product_matches) if product_matches else None
            
            if image_embedding:
                # Convert to JSON string
                if isinstance(image_embedding, list):
                    image_embedding_json = json.dumps(image_embedding)
                else:
                    image_embedding_json = image_embedding
                logger.info(f"📊 Saving embedding for message {message_id[:20]}")
            else:
                image_embedding_json = None
                logger.info(f"⚠️ No embedding provided for message {message_id[:20]}")
            
            message_text = message.get('text', '')
            if not message_text or not message_text.strip():
                if image_urls:
                    message_text = "[Image sent]"
                else:
                    message_text = "[No text]"
            
            images_json = json.dumps(image_urls)
            
            cursor.execute("""
                INSERT INTO business_messages 
                (id, conversation_id, sender_name, sender_id, message_text, 
                has_images, image_urls, image_data, product_matches, embedding, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                ON DUPLICATE KEY UPDATE
                has_images = VALUES(has_images),
                image_urls = VALUES(image_urls),
                product_matches = VALUES(product_matches),
                embedding = VALUES(embedding)
            """, (
                message_id,
                conversation_id,
                message.get('from_name'),
                message.get('from_id'),
                message_text,
                len(image_urls) > 0,
                images_json,
                None,
                product_matches_json,
                image_embedding_json
            ))
            
            conn.commit()
            logger.info(f"💾 Message {message_id[:20]} saved (embedding: {image_embedding is not None})")
            
        except Exception as e:
            logger.error(f"Error saving message with images: {e}")
        finally:
            cursor.close()
                    

    def get_message_images(self, message_id: str) -> Dict:
        """
        Retrieve image URLs from a message
        """
        conn = self.db._get_connection()
        if not conn:
            return {}
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT id, has_images, image_urls, product_matches
                FROM business_messages 
                WHERE id = %s
            """, (message_id,))
            
            result = cursor.fetchone()
            
            if result and result.get('image_urls'):
                result['image_urls'] = json.loads(result['image_urls'])
            
            if result and result.get('product_matches'):
                result['product_matches'] = json.loads(result['product_matches'])
            
            return result or {}
            
        except Exception as e:
            logger.error(f"Error retrieving message images: {e}")
            return {}
        finally:
            cursor.close()


    def get_all_messages_with_images(self, limit: int = 50) -> List[Dict]:
        """
        Get all messages that have images
        
        Returns:
            List of messages with image info
        """
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT id, conversation_id, sender_name, message_text, 
                    has_images, image_urls, product_matches, created_at, replied
                FROM business_messages 
                WHERE has_images = TRUE 
                ORDER BY created_at DESC 
                LIMIT %s
            """, (limit,))
            
            results = cursor.fetchall()
            
            for result in results:
                if result.get('image_urls'):
                    result['image_urls'] = json.loads(result['image_urls'])
                if result.get('product_matches'):
                    result['product_matches'] = json.loads(result['product_matches'])
            
            return results
            
        except Exception as e:
            logger.error(f"Error getting messages with images: {e}")
            return []
        finally:
            cursor.close()


    def _update_message_with_image_reply(self, message_id: str, replied: bool, reply_text: str, product_matches: List[Dict]):
        """Update message with reply and product match info"""
        conn = self.db._get_connection()
        if not conn:
            return
        
        cursor = conn.cursor()
        try:
            products_json = json.dumps(product_matches) if product_matches else None
            
            cursor.execute("""
                UPDATE business_messages 
                SET replied = %s, reply_text = %s, auto_replied = %s, 
                    product_matches = %s, replied_at = NOW()
                WHERE id = %s
            """, (replied, reply_text, True, products_json, message_id))
            
            conn.commit()
            logger.info(f"💾 Message {message_id[:20]} updated with reply and {len(product_matches)} product matches")
        except Exception as e:
            logger.error(f"Error updating message: {e}")
        finally:
            cursor.close()


    def _notify_product_check_result(self, sender_name: str, original_text: str, reply_text: str, product_matches: List[Dict]):
        """Notify user about product check result"""
        if product_matches:
            product = product_matches[0]
            notification = f"""
    📸 **Product Detected in Message!**

    **From:** {sender_name}
    **Product Found:** {product.get('product_name')}
    **Match Confidence:** {product.get('confidence', 0):.1%}
    **Original:** "{original_text[:80]}..."

    ✅ Auto-reply sent with product info!
    **Reply:** "{reply_text[:100]}..."
    """
            spoken = f"Product detected in {sender_name}'s message. Found {product.get('product_name')}. Auto-replied."
        else:
            notification = f"""
    📸 **Image Received - No Product Match**

    **From:** {sender_name}
    **Original:** "{original_text[:80]}..."

    ⚠️ No matching product found in database.
    **Reply:** "{reply_text[:100]}..."
    """
            spoken = f"Image received from {sender_name}. No product match found."
        
        if self.notification_callback:
            self.notification_callback(notification, {
                'type': 'product_check_result',
                'sender': sender_name,
                'product_found': len(product_matches) > 0,
                'product': product_matches[0] if product_matches else None,
                'spoken': spoken
            })
        else:
            print(notification)


    def check_product_from_image_direct(self, image_path: str) -> Dict:
        """
        Public method to check if product exists from image file
        
        Args:
            image_path: Path to image file
        
        Returns:
            Dict with product match results
        """
        try:
            image = cv2.imread(image_path)
            if image is None:
                return {'found': False, 'error': 'Invalid image file'}
            
            if hasattr(self, 'vision_engine') and self.vision_engine:
                similar = self.vision_engine.find_similar_products(image, top_k=3)
                
                if similar and similar[0]['similarity'] > 0.85:
                    return {
                        'found': True,
                        'product_id': similar[0]['id'],
                        'product_name': similar[0]['name'],
                        'category': similar[0]['category'],
                        'color': similar[0].get('color'),
                        'confidence': similar[0]['similarity'],
                        'all_matches': similar
                    }
            
            return {'found': False, 'error': 'No matching product'}
            
        except Exception as e:
            logger.error(f"Product check error: {e}")
            return {'found': False, 'error': str(e)}
    
    # ============================================================================
    # MESSAGE HANDLING
    # ============================================================================

    def _get_conversation_history(self, conversation_id: str, limit: int = 5) -> List[Dict]:
        """
        Get last N messages from this conversation for context
        
        Args:
            conversation_id: The conversation ID
            limit: Number of previous messages to fetch (default 5)
        
        Returns:
            List of previous messages with both user and assistant replies
        """
        if not conversation_id:
            return []
        
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            # Get last N messages from this conversation (ordered by time)
            cursor.execute("""
                SELECT 
                    id,
                    message_text,
                    reply_text,
                    sender_name,
                    created_at,
                    replied_at
                FROM business_messages 
                WHERE conversation_id = %s 
                AND replied = TRUE
                ORDER BY created_at DESC 
                LIMIT %s
            """, (conversation_id, limit))
            
            rows = cursor.fetchall()
            
            # Reverse to get chronological order (oldest first)
            rows.reverse()
            
            while cursor.nextset():
                pass
            
            return rows
            
        except Exception as e:
            logger.error(f"Error getting conversation history: {e}")
            return []
        finally:
            cursor.close()

    def _get_pending_image_message(self, conversation_id: str, within_seconds: int = 60) -> Optional[Dict]:
        """
        Check if there's a recent image message without reply in this conversation
        
        Args:
            conversation_id: Facebook conversation ID
            within_seconds: Time window to check (default 30 seconds)
        
        Returns:
            Image message dict if found, None otherwise
        """
        if not conversation_id:
            return None
        
        conn = self.db._get_connection()
        if not conn:
            return None
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT id, message_text, image_urls, has_images, created_at
                FROM business_messages 
                WHERE conversation_id = %s 
                AND has_images = TRUE 
                AND replied = FALSE
                AND created_at > DATE_SUB(NOW(), INTERVAL %s SECOND)
                ORDER BY created_at ASC
                LIMIT 1
            """, (conversation_id, within_seconds))
            
            result = cursor.fetchone()
            
            while cursor.nextset():
                pass
            
            if result:
                logger.info(f"   📸 Found pending image message from {result['created_at']}")
                return result
            
            return None
            
        except Exception as e:
            logger.error(f"Error checking pending image: {e}")
            return None
        finally:
            cursor.close()


    def _get_pending_text_message(self, conversation_id: str, within_seconds: int = 60) -> Optional[Dict]:
        """
        Check if there's a recent text message without reply in this conversation
        """
        if not conversation_id:
            return None
        
        conn = self.db._get_connection()
        if not conn:
            return None
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT id, message_text, created_at
                FROM business_messages 
                WHERE conversation_id = %s 
                AND has_images = FALSE 
                AND replied = FALSE
                AND message_text IS NOT NULL
                AND message_text != ''
                AND created_at > DATE_SUB(NOW(), INTERVAL %s SECOND)
                ORDER BY created_at ASC
                LIMIT 1
            """, (conversation_id, within_seconds))
            
            result = cursor.fetchone()
            
            while cursor.nextset():
                pass
            
            return result
            
        except Exception as e:
            logger.error(f"Error checking pending text: {e}")
            return None
        finally:
            cursor.close()


    def _combine_image_and_text_response(self, image_message: Dict, text_message: Dict, 
                                        account: Dict, page_id: str) -> str:
        """
        Generate a combined response for image + text messages
        """
        # Process the image for product detection
        image_urls = json.loads(image_message.get('image_urls', '[]'))
        
        product_matches = []
        for img_url in image_urls:
            result = self._check_product_from_image(img_url)
            if result.get('found'):
                product_matches.append(result)
        
        # Get the text question
        question = text_message.get('message_text', '')
        
        if product_matches:
            best_product = product_matches[0]
            
            # Check if question is about availability
            if any(word in question.lower() for word in ['available', 'stock', 'price', 'cost']):
                reply = self._generate_product_availability_reply(
                    text_message.get('sender_name', 'Customer'), 
                    best_product, 
                    question
                )
            else:
                reply = self._generate_product_confirmation_reply(
                    text_message.get('sender_name', 'Customer'),
                    best_product,
                    question
                )
            
            # Update both messages as replied with same product matches
            self._update_message_reply(image_message['id'], True, reply, product_matches)
            self._update_message_reply(text_message['id'], True, reply, product_matches)
            
            return reply
        else:
            reply = self._generate_no_product_with_text_reply(
                text_message.get('sender_name', 'Customer'),
                question
            )
            self._update_message_reply(image_message['id'], True, reply, [])
            self._update_message_reply(text_message['id'], True, reply, [])
            return reply
        
    def _get_conversation_messages_from_db(self, conversation_id: str, limit: int = 20) -> List[Dict]:
        """
        Get ALL messages from a conversation from database (both customer and page)
        """
        if not conversation_id:
            return []
        
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT 
                    id,
                    sender_id,
                    sender_name,
                    message_text,
                    reply_text,
                    has_images,
                    created_at,
                    replied,
                    replied_at
                FROM business_messages 
                WHERE conversation_id = %s 
                ORDER BY created_at ASC
                LIMIT %s
            """, (conversation_id, limit))
            
            messages = cursor.fetchall()
            
            while cursor.nextset():
                pass
            
            return messages
            
        except Exception as e:
            logger.error(f"Error getting conversation messages: {e}")
            return []
        finally:
            cursor.close()

    def _check_new_messages(self):
        """Combine multiple customer messages before replying"""
        try:
            accounts = self.business_engine.get_accounts()
            facebook_accounts = [a for a in accounts if a.get('platform') == 'facebook']
            
            for account in facebook_accounts:
                account_id = account.get('account_id')
                page_id = account.get('credentials', {}).get('page_id')
                
                if not page_id:
                    continue
                
                if not hasattr(self, 'page_sender_id'):
                    self.page_sender_id = page_id
                    logger.info(f"✅ Page sender ID set: {page_id}")
                
                # Fetch all recent messages (last 1 hour)
                all_messages = self._fetch_recent_messages(page_id, account_id)
                
                if not all_messages:
                    logger.info("📭 No recent messages found")
                    return
                
                # Group by conversation
                conv_messages = {}
                for msg in all_messages:
                    conv_id = msg.get('conversation_id')
                    if conv_id not in conv_messages:
                        conv_messages[conv_id] = []
                    conv_messages[conv_id].append(msg)
                
                # Process each conversation
                for conv_id, messages in conv_messages.items():
                    # Sort by time (oldest first)
                    messages.sort(key=lambda x: x.get('timestamp', 0))
                    
                    # Find the last page reply time
                    last_page_reply_time = 0
                    for msg in messages:
                        if msg.get('from_id') == self.page_sender_id:
                            last_page_reply_time = msg.get('timestamp', 0)
                    
                    # Collect ALL customer messages AFTER the last page reply
                    pending_messages = []
                    for msg in messages:
                        msg_time = msg.get('timestamp', 0)
                        msg_sender = msg.get('from_id')
                        
                        # Skip messages from page
                        if msg_sender == self.page_sender_id:
                            continue
                        
                        # Only collect messages after last page reply
                        if msg_time > last_page_reply_time:
                            # Skip messages older than 1 hour
                            if time.time() - msg_time > 3600:
                                continue
                            
                            pending_messages.append(msg)
                    
                    if not pending_messages:
                        logger.info(f"📭 No pending messages in {conv_id[:20]}")
                        continue
                    
                    # Check if there's already a page reply after the last customer message
                    last_customer_time = pending_messages[-1].get('timestamp', 0)
                    has_page_reply_after = False
                    for msg in messages:
                        if (msg.get('from_id') == self.page_sender_id and 
                            msg.get('timestamp', 0) > last_customer_time):
                            has_page_reply_after = True
                            break
                    
                    if has_page_reply_after:
                        logger.info(f"⏭️ Page already replied to last message in {conv_id[:20]}")
                        continue
                    
                    # Wait a bit to see if customer sends more messages
                    time_since_last_msg = time.time() - last_customer_time
                    if time_since_last_msg < 5:  # Wait 5 seconds for more messages
                        logger.info(f"⏸️ Waiting for more messages in {conv_id[:20]} ({time_since_last_msg:.1f}s since last)")
                        continue
                    
                    # COMBINE all pending messages
                    combined_text = ""
                    image_urls = []
                    has_image = False
                    
                    for i, msg in enumerate(pending_messages):
                        msg_text = msg.get('text', '')
                        if msg_text:
                            combined_text += f"[Message {i+1}]: {msg_text}\n"
                        
                        if msg.get('has_image'):
                            has_image = True
                            image_urls.extend(msg.get('image_urls', []))
                    
                    logger.info(f"📦 Combining {len(pending_messages)} messages in {conv_id[:20]}")
                    logger.info(f"   Combined text: {combined_text[:100]}...")
                    logger.info(f"   Has image: {has_image}")
                    
                    # Create a combined message object
                    combined_message = {
                        'id': f"combined_{conv_id}_{int(time.time())}",
                        'conversation_id': conv_id,
                        'text': combined_text,
                        'from_name': pending_messages[-1].get('from_name', 'Customer'),
                        'from_id': pending_messages[-1].get('from_id'),
                        'created_time': datetime.now().isoformat(),
                        'timestamp': time.time(),
                        'image_urls': image_urls,
                        'has_image': has_image,
                        'is_combined': True,
                        'original_messages': pending_messages
                    }
                    
                    # Process the combined message
                    if has_image:
                        self._process_message_with_image(combined_message, account, page_id)
                    else:
                        self._process_new_message(combined_message, account, page_id)
                    
                    # Mark all original messages as processed
                    for msg in pending_messages:
                        self.processed_message_ids.add(msg.get('id'))
                        
        except Exception as e:
            logger.error(f"Error checking messages: {e}")


    def _has_page_replied_to_message(self, conversation_id: str, message_id: str) -> bool:
        """
        Check if page has already replied to this specific message
        """
        if not conversation_id or not message_id:
            return False
        
        conn = self.db._get_connection()
        if not conn:
            return False
        
        cursor = conn.cursor()
        try:
            # First, get the message's created time
            cursor.execute("""
                SELECT created_at, sender_id FROM business_messages WHERE id = %s
            """, (message_id,))
            result = cursor.fetchone()
            
            if not result:
                return False
            
            msg_time = result[0]
            msg_sender = result[1]
            
            # If this message is from the page itself, no need to reply
            if msg_sender == self.page_sender_id:
                return True
            
            # Check if page has replied to THIS conversation AFTER this message
            cursor.execute("""
                SELECT id, created_at, reply_text 
                FROM business_messages 
                WHERE conversation_id = %s 
                AND sender_id = %s
                AND created_at > %s
                ORDER BY created_at ASC
                LIMIT 1
            """, (conversation_id, self.page_sender_id, msg_time))
            
            page_reply = cursor.fetchone()
            
            if page_reply:
                logger.info(f"   📌 Found page reply at {page_reply[1]} for message {message_id[:20]}")
                return True
            else:
                logger.info(f"   📌 No page reply found for message {message_id[:20]}")
                return False
            
        except Exception as e:
            logger.error(f"Error checking page reply: {e}")
            return False
        finally:
            cursor.close()

    def _fetch_messages_with_images(self, page_id: str, account_id: str) -> List[Dict]:
        """
        Fetch ONLY messages that have images (for quick image detection)
        Use this when you need to find product from image
        """
        connector = self.business_engine.connectors.get(account_id)
        if not connector:
            return []
        
        access_token = connector.access_tokens.get(page_id)
        if not access_token:
            return []
        
        twenty_four_hours_ago = datetime.now().timestamp() - 86400
        
        url = f"https://graph.facebook.com/v18.0/{page_id}/conversations"
        params = {
            'access_token': access_token,
            'fields': 'id,messages{id,message,created_time,from,attachments{image_data,url,file_url}}',
            'limit': 30
        }
        
        try:
            response = requests.get(url, params=params, timeout=30)
            if response.status_code == 200:
                data = response.json()
                image_messages = []
                
                for conv in data.get('data', []):
                    conversation_id = conv.get('id')
                    conv_messages = conv.get('messages', {}).get('data', [])
                    
                    for msg in conv_messages:
                        from_data = msg.get('from', {})
                        
                        if from_data.get('id') != page_id:
                            created_time = msg.get('created_time')
                            if created_time:
                                try:
                                    msg_time = datetime.fromisoformat(created_time.replace('Z', '+00:00'))
                                    
                                    if msg_time.timestamp() >= twenty_four_hours_ago:
                                        attachments = msg.get('attachments', {}).get('data', [])
                                        image_urls = []
                                        
                                        for att in attachments:
                                            if 'image_data' in att:
                                                img_url = att['image_data'].get('url')
                                                if img_url:
                                                    image_urls.append(img_url)
                                        
                                        if image_urls:
                                            image_messages.append({
                                                'id': msg.get('id'),
                                                'conversation_id': conversation_id,
                                                'text': msg.get('message', ''),
                                                'from_name': from_data.get('name', 'Anonymous'),
                                                'from_id': from_data.get('id'),
                                                'created_time': created_time,
                                                'timestamp': msg_time.timestamp(),
                                                'image_urls': image_urls,
                                                'has_image': True
                                            })
                                except Exception as e:
                                    logger.debug(f"Time parse error: {e}")
                                    pass
                
                image_messages.sort(key=lambda x: x.get('timestamp', 0))
                logger.info(f"📸 Found {len(image_messages)} messages with images")
                return image_messages
            else:
                logger.error(f"Facebook API error: {response.status_code}")
                return []
                
        except Exception as e:
            logger.error(f"Error fetching messages with images: {e}")
            return []


    def _fetch_unread_conversations(self, page_id: str, account_id: str) -> List[Dict]:
        """
        Fetch ALL conversations with recent messages (last 1 hour)
        """
        connector = self.business_engine.connectors.get(account_id)
        if not connector:
            return []
        
        access_token = connector.access_tokens.get(page_id)
        if not access_token:
            return []
        
        one_hour_ago = datetime.now().timestamp() - 3600  # Last 1 hour
        
        url = f"https://graph.facebook.com/v18.0/{page_id}/conversations"
        params = {
            'access_token': access_token,
            'fields': 'id,messages{id,message,created_time,from,attachments{image_data,url}}',
            'limit': 30
        }
        
        try:
            response = requests.get(url, params=params, timeout=30)
            if response.status_code == 200:
                data = response.json()
                conversations = []
                
                for conv in data.get('data', []):
                    conv_messages = conv.get('messages', {}).get('data', [])
                    
                    if conv_messages:
                        # Sort by created_time (newest first)
                        conv_messages.sort(key=lambda x: x.get('created_time', ''), reverse=True)
                        last_msg = conv_messages[0]
                        
                        # Check if message is from last hour
                        created_time = last_msg.get('created_time')
                        if created_time:
                            try:
                                msg_time = datetime.fromisoformat(created_time.replace('Z', '+00:00'))
                                if msg_time.timestamp() >= one_hour_ago:
                                    # Also check if this message is FROM customer (not page)
                                    from_data = last_msg.get('from', {})
                                    if from_data.get('id') != page_id:
                                        conversations.append({
                                            'conversation_id': conv.get('id'),
                                            'unread_count': conv.get('unread_count', 0),
                                            'last_message': last_msg
                                        })
                                        logger.info(f"   📬 Recent conversation: {conv.get('id')[:20]} (from: {from_data.get('name')})")
                            except:
                                pass
                
                logger.info(f"📬 Found {len(conversations)} conversations with recent messages")
                return conversations
            else:
                logger.error(f"Facebook API error: {response.status_code}")
                return []
                
        except Exception as e:
            logger.error(f"Error fetching conversations: {e}")
            return []

    def _fetch_conversation_messages(self, conversation_id: str, page_id: str, account_id: str, limit: int = 20) -> List[Dict]:
        """
        Fetch last N messages from a specific conversation (for full context)
        """
        connector = self.business_engine.connectors.get(account_id)
        if not connector:
            return []
        
        access_token = connector.access_tokens.get(page_id)
        if not access_token:
            return []
        
        url = f"https://graph.facebook.com/v18.0/{conversation_id}/messages"
        params = {
            'access_token': access_token,
            'fields': 'id,message,created_time,from,attachments{image_data,url}',
            'limit': limit
        }
        
        try:
            response = requests.get(url, params=params, timeout=30)
            if response.status_code == 200:
                data = response.json()
                messages = []
                
                for msg in data.get('data', []):
                    from_data = msg.get('from', {})
                    attachments = msg.get('attachments', {}).get('data', [])
                    image_urls = []
                    
                    for att in attachments:
                        if 'image_data' in att:
                            img_url = att['image_data'].get('url')
                            if img_url:
                                image_urls.append(img_url)
                    
                    messages.append({
                        'id': msg.get('id'),
                        'text': msg.get('message', ''),
                        'from_name': from_data.get('name', ''),
                        'from_id': from_data.get('id', ''),
                        'created_time': msg.get('created_time'),
                        'has_image': len(image_urls) > 0,
                        'image_urls': image_urls
                    })
                
                # Sort oldest first for context
                messages.sort(key=lambda x: x.get('created_time', ''))
                logger.info(f"📜 Fetched {len(messages)} messages from conversation {conversation_id[:20]}")
                return messages
            else:
                return []
        except Exception as e:
            logger.error(f"Error fetching conversation messages: {e}")
            return []
        


    def detect_catalog_query(self, message_text: str) -> str:
        """
        Detect what the customer is asking about
        Returns: 'catalog', 'category', 'stock', 'new', or None
        """
        message_lower = message_text.lower()
        
        # Catalog queries (show all categories)
        catalog_keywords = [
            'ki ki ase', 'কি কি আছে', 'what products', 'what do you have',
            'product list', 'catalog', 'kita ase', 'ki ache', 'sob product',
            'all products', 'সব প্রোডাক্ট', 'kichu ase', 'কিছু আছে'
        ]
        
        # Category specific queries
        categories = ['watch', 'ঘড়ি', 'cloth', 'কাপড়', 'pant', 'প্যান্ট', 
                    'shirt', 'শার্ট', 'shoe', 'জুতা', 'bag', 'ব্যাগ']
        
        # New products queries
        new_keywords = ['new', 'নতুন', 'new arrival', 'latest', 'recent']
        
        for keyword in catalog_keywords:
            if keyword in message_lower:
                return 'catalog'
        
        for keyword in new_keywords:
            if keyword in message_lower:
                return 'new'
        
        for category in categories:
            if category in message_lower:
                return 'category'
        
        return None


    def _get_product_catalog_summary(self) -> str:
        """
        Get a summary of all products from database by category (without prices)
        """
        conn = self.db._get_connection()
        if not conn:
            return ""
        
        cursor = conn.cursor(dictionary=True)
        try:
            # Get all products grouped by category
            cursor.execute("""
                SELECT category, GROUP_CONCAT(DISTINCT name SEPARATOR ', ') as products
                FROM products 
                WHERE category IS NOT NULL AND category != ''
                GROUP BY category
            """)
            
            rows = cursor.fetchall()
            
            if not rows:
                cursor.execute("SELECT GROUP_CONCAT(DISTINCT name SEPARATOR ', ') as products FROM products")
                result = cursor.fetchone()
                if result and result['products']:
                    return f"📦 আমাদের প্রোডাক্ট: {result['products']}"
                return "আমাদের বিভিন্ন প্রোডাক্ট আছে। আপনি কোন ক্যাটাগরি দেখতে চান?"
            
            # Format nicely by category (NO PRICES)
            catalog_lines = []
            for row in rows:
                category = row['category']
                products = row['products']
                catalog_lines.append(f"📁 {category}: {products}")
            
            return "\n".join(catalog_lines)
            
        except Exception as e:
            logger.error(f"Error getting catalog: {e}")
            return ""
        finally:
            cursor.close()


    
    def _has_customer_sent_image(self, conversation_id: str, after_time: str = None) -> bool:
        """
        Check if customer has sent an image in this conversation
        """
        conn = self.db._get_connection()
        if not conn:
            return False
        
        cursor = conn.cursor()
        try:
            if after_time:
                cursor.execute("""
                    SELECT id FROM business_messages 
                    WHERE conversation_id = %s 
                    AND has_images = TRUE
                    AND sender_id != %s
                    AND created_at > %s
                    LIMIT 1
                """, (conversation_id, self.page_sender_id, after_time))
            else:
                cursor.execute("""
                    SELECT id FROM business_messages 
                    WHERE conversation_id = %s 
                    AND has_images = TRUE
                    AND sender_id != %s
                    LIMIT 1
                """, (conversation_id, self.page_sender_id))
            
            result = cursor.fetchone()
            return result is not None
            
        except Exception as e:
            logger.error(f"Error checking customer image: {e}")
            return False
        finally:
            cursor.close()


    def _get_last_customer_image(self, conversation_id: str) -> Optional[Dict]:
        """
        Get the last image sent by customer in this conversation
        """
        conn = self.db._get_connection()
        if not conn:
            return None
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT id, message_text, image_urls, created_at
                FROM business_messages 
                WHERE conversation_id = %s 
                AND has_images = TRUE
                AND sender_id != %s
                ORDER BY created_at DESC
                LIMIT 1
            """, (conversation_id, self.page_sender_id))
            
            return cursor.fetchone()
            
        except Exception as e:
            logger.error(f"Error getting customer image: {e}")
            return None
        finally:
            cursor.close()


    def _generate_reply_with_context(self, message_text: str, sender_name: str,
                                  product_info: Dict, customer_history: List,
                                  conversation_history: List) -> str:
        """
        Generate reply in ENGLISH (will be translated to Bangla later)
        FIXED: Strict rules to prevent wrong price and hallucinated information
        """
        
        message_lower = message_text.lower()
        
        # Get conversation_id from history if available
        conversation_id = None
        if conversation_history and len(conversation_history) > 0:
            conversation_id = conversation_history[0].get('conversation_id')

        # ===== FIX: Normalize product_info field names =====
        if product_info:
            # Convert from embedding format to expected format
            normalized_product = {
                'name': product_info.get('product_name') or product_info.get('name', ''),
                'product_id': product_info.get('product_id') or product_info.get('id'),
                'price': product_info.get('price', 0),
                'color': product_info.get('color', ''),
                'confidence': product_info.get('confidence', 0)
            }
            
            # If price is 0, try to fetch from database
            if normalized_product['price'] == 0 and normalized_product.get('product_id'):
                conn = self.db._get_connection()
                if conn:
                    cursor = conn.cursor(dictionary=True)
                    try:
                        cursor.execute("SELECT price FROM products WHERE id = %s", (normalized_product['product_id'],))
                        result = cursor.fetchone()
                        if result and result.get('price'):
                            normalized_product['price'] = result['price']
                            logger.info(f"💰 Fetched price from DB: {normalized_product['price']} Taka for {normalized_product['name']}")
                    except Exception as e:
                        logger.error(f"Error fetching price: {e}")
                    finally:
                        cursor.close()
            
            product_info = normalized_product
            logger.info(f"🎯 Normalized product info: {product_info['name']} (price: {product_info['price']} Taka)")

        # ===== If no product_info from text, find from conversation images =====
        is_asking_about_product = any(word in message_lower for word in [
            'price', 'dam', 'koto', 'cost', 'color', 'colour', 'rang',
            'stock', 'available', 'ase', 'ache', 'have', 'kinbo', 'order'
        ])
        
        if is_asking_about_product and not product_info and conversation_id:
            # Find which product customer is asking about from recent images
            product_info = self._find_product_from_conversation_context(conversation_id, message_text)
            if product_info:
                logger.info(f"📦 Identified product from conversation context: {product_info.get('name')}")
        
        # ===== CHECK IF CUSTOMER HAS SENT AN IMAGE =====
        has_image = self._has_customer_sent_image(conversation_id) if conversation_id else False
        
        # ===== IF NO IMAGE AND ASKING ABOUT PRODUCT =====
        is_asking_about_product = any(phrase in message_lower for phrase in [
            'what products', 'ki ki product', 'ki ki ase', 'what do you have',
            'product list', 'catalog', 'kita ase', 'ki ache', 'price', 'dam',
            'koto', 'cost', 'available', 'ase', 'ache', 'stock'
        ])
        
        # If customer is asking about product but hasn't sent an image yet
        if is_asking_about_product and not has_image and not product_info:
            return "Could you please send me a picture of the product you're looking for? That will help me identify it and give you accurate information."
        
        # ===== IF CUSTOMER HAS SENT AN IMAGE OR HAS PRODUCT_INFO, PROCESS NORMALLY =====
        
        # ===== CRITICAL FIX: DIRECT REPLIES FOR PRICE/STOCK QUERIES (NO AI) =====
        if product_info:
            product_name = product_info.get('name', '')
            product_price = product_info.get('price', 0)
            product_color = product_info.get('color', '')
            
            logger.info(f"🎯 Generating reply for product: {product_name} (price: {product_price} Taka)")
            
            # ===== RULE 1: ALWAYS use database price, NEVER hallucinate =====
            # ===== RULE 2: NEVER convert to dollars or any other currency =====
            # ===== RULE 3: If price is 0, say "unknown" instead of making up a price =====
            
            # Check for price inquiry
            if any(word in message_lower for word in ['price', 'dam', 'koto', 'কত', 'দাম', 'মূল্য', '多少钱']):
                if product_price and product_price > 0:
                    # DIRECT REPLY - NO AI INVOLVED
                    reply = f"{product_name} costs {int(product_price)} Taka. Would you like to order this?"
                    logger.info(f"   💬 DIRECT PRICE REPLY: {reply}")
                    return reply
                else:
                    reply = f"Let me check the price for {product_name}. Please wait a moment."
                    logger.info(f"   💬 PRICE NOT AVAILABLE REPLY: {reply}")
                    return reply
            
            # Check for stock/availability inquiry
            elif any(word in message_lower for word in ['stock', 'available', 'ase', 'ache', 'আছে', 'স্টক', 'have', 'in stock']):
                if product_price and product_price > 0:
                    reply = f"Yes, {product_name} is in stock! Price is {int(product_price)} Taka. Would you like to order?"
                    logger.info(f"   💬 DIRECT STOCK REPLY: {reply}")
                    return reply
                else:
                    reply = f"Yes, {product_name} is available. Would you like to know the price?"
                    logger.info(f"   💬 STOCK WITHOUT PRICE REPLY: {reply}")
                    return reply
            
            # Check for color inquiry
            elif any(word in message_lower for word in ['color', 'colour', 'rang', 'রং', 'কি রং']):
                if product_color:
                    if product_price and product_price > 0:
                        reply = f"{product_name} is available in {product_color}. Price is {int(product_price)} Taka. Would you like to order?"
                    else:
                        reply = f"{product_name} is available in {product_color}. Would you like to know the price?"
                    logger.info(f"   💬 DIRECT COLOR REPLY: {reply}")
                    return reply
                else:
                    if product_price and product_price > 0:
                        reply = f"{product_name} costs {int(product_price)} Taka. Would you like to order?"
                    else:
                        reply = f"Yes, we have {product_name} in stock! Would you like to know the price?"
                    logger.info(f"   💬 COLOR NOT AVAILABLE REPLY: {reply}")
                    return reply
            
            # Check for order confirmation (yes/ji response)
            elif any(word in message_lower for word in ['yes', 'ji', 'হ্যাঁ', 'জ্বি', 'ok', 'ঠিক আছে', 'order', 'অর্ডার', 'kinbo', 'নিবো', 'চাই']):
                if product_price and product_price > 0:
                    reply = f"Thank you! To order {product_name} ({int(product_price)} Taka), please share your name, delivery address, and phone number."
                else:
                    reply = f"Thank you for your interest in {product_name}! Please share your delivery address and phone number to proceed."
                logger.info(f"   💬 DIRECT ORDER REPLY: {reply}")
                return reply
            
            # General confirmation (when customer just says "ok" or acknowledges)
            else:
                if product_price and product_price > 0:
                    reply = f"Yes, we have {product_name} in stock! Price is {int(product_price)} Taka. Would you like to order?"
                else:
                    reply = f"Yes, we have {product_name} in stock! Would you like to know the price?"
                logger.info(f"   💬 DIRECT CONFIRMATION REPLY: {reply}")
                return reply
        
        # ===== NO PRODUCT_INFO - Ask for image =====
        if is_asking_about_product:
            return "Could you please send me a picture of the product you're interested in? That will help me identify it and give you accurate information."
        
        # ===== GENERAL CONVERSATION (no product_info, not asking about product) =====
        product_catalog = self._get_product_catalog_summary()
        
        history_text = ""
        if conversation_history:
            history_text = "\nPrevious conversation:\n"
            for msg in conversation_history[-3:]:
                user_msg = msg.get('message_text', '')
                assistant_reply = msg.get('reply_text', '')
                if user_msg:
                    history_text += f"Customer: {user_msg[:100]}\n"
                if assistant_reply:
                    history_text += f"Assistant: {assistant_reply[:100]}\n"
            history_text += f"\nCustomer (now): {message_text}\n"
        
        prompt = f"""
    You are a helpful customer support agent for Mind Fuel.

    {product_catalog if product_catalog else "Products: Pulse Oximeter, Watches, Heating Pads"}

    {history_text}

    Customer Question: "{message_text}"

    IMPORTANT RULES:
    1. ONLY answer based on the information above
    2. DO NOT make up prices or product names
    3. If you don't know something, say "Let me check that for you"
    4. Keep reply SHORT (15-25 words)
    5. Reply in ENGLISH only

    Write your reply:
    """
        
        try:
            messages = [
                {"role": "system", "content": "You are a helpful customer support agent. NEVER make up prices or product names. If unsure, ask for clarification."},
                {"role": "user", "content": prompt}
            ]
            english_reply = self.cognitive.reply_generator.groq.get_completion(messages, max_tokens=150, temperature=0.3)  # Lower temperature = less hallucination
            return english_reply.strip()
            
        except Exception as e:
            logger.error(f"Reply generation error: {e}")
            return f"How can I help you today?"
    

    def extract_quantity_from_message(self, message_text: str) -> int:
        """
        Extract quantity from customer message
        Returns 1 if no quantity specified
        """
        import re
        
        message_lower = message_text.lower()
        
        # Patterns for quantity - ORDER MATTERS (more specific first)
        patterns = [
            r'(\d+)\s*(?:ta|টি|pieces|pcs|piece|unit|ইউনিট)',
            r'(\d+)\s*(?:lagbe|লাগবে|need|দরকার|chai|চাই)',
            r'(\d+)\s*(?:kinbo|নিবো|order)',
            r'(\d+)\s*(?:piece|pcs)',
            r'(\d+)'  # Catch any number as last resort
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, message_lower)
            if matches:
                # Take the first number found
                quantity = int(matches[0])
                if 1 <= quantity <= 100:  # Sanity check
                    return quantity
        
        return 1  # Default to 1
    
    def detect_same_product_request(self, message_text: str) -> bool:
        """
        Detect if customer wants the same product as before
        """
        message_lower = message_text.lower()
        
        same_product_keywords = [
            'same product', 'same item', 'same thing',
            'abar oi', 'আবার ঐ', 'same ta', 'same টা',
            'previous product', 'last product', 'age er product',
            'same jinish', 'same জিনিস', 'same tai', 'same টাই',
            'same product', 'same ta', 'same টা', 'abar', 'আবার',
            'previous ta', 'previous টা', 'last order', 'last ta',
            'same thing', 'same jinish', 'purono product', 'পুরনো প্রোডাক্ট'
        ]
        
        return any(keyword in message_lower for keyword in same_product_keywords)

    
    def _notify_message_replied_bilingual(self, sender_name: str, original_text: str, reply_text: str, analysis: Dict, lang_info: Dict):
        """Notify user about auto-reply with language info"""
        
        intent = analysis.get('intent', 'general')
        detected_lang = lang_info.get('detected_language', 'unknown')
        
        notification = f"""
    💬 **Auto-Replied to Message**

    **From:** {sender_name}
    **Language:** {detected_lang.upper()}
    **Intent:** {intent}
    **Original:** "{original_text[:80]}..."
    **Reply Sent:** "{reply_text[:120]}..."

    ✅ Customer has been responded to automatically in {detected_lang}.
    """
        
        # Short spoken version
        spoken = f"Auto-replied to {sender_name}'s {detected_lang} message about {intent}."
        
        if self.notification_callback:
            self.notification_callback(notification, {
                'type': 'message_auto_replied',
                'sender': sender_name,
                'reply': reply_text,
                'intent': intent,
                'language': detected_lang,
                'spoken': spoken
            })
        else:
            print(notification)


    # ============================================================================
    # ORDER MANAGEMENT METHODS (ADD THESE)
    # ============================================================================

    def get_conversation_state(self, conversation_id: str) -> Dict:
        """Get current state for a conversation"""
        conn = self.db._get_connection()
        if not conn:
            return {'state': 'idle', 'collected_data': {}}
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT state, collected_data, product_info 
                FROM conversation_states 
                WHERE conversation_id = %s
            """, (conversation_id,))
            
            result = cursor.fetchone()
            
            if result:
                return {
                    'state': result['state'],
                    'collected_data': json.loads(result['collected_data']) if result['collected_data'] else {},
                    'product_info': json.loads(result['product_info']) if result['product_info'] else {}
                }
            else:
                return {'state': 'idle', 'collected_data': {}, 'product_info': {}}
                
        except Exception as e:
            self.logger.error(f"Error getting conversation state: {e}")
            return {'state': 'idle', 'collected_data': {}, 'product_info': {}}
        finally:
            cursor.close()

    def update_conversation_state(self, conversation_id: str, customer_id: str, 
                                state: str, collected_data: Dict, product_info: Dict = None):
        """Update conversation state"""
        conn = self.db._get_connection()
        if not conn:
            return False
        
        cursor = conn.cursor()
        try:
            # Check if exists
            cursor.execute("SELECT id FROM conversation_states WHERE conversation_id = %s", (conversation_id,))
            exists = cursor.fetchone()
            
            product_info_json = json.dumps(product_info) if product_info else None
            
            if exists:
                cursor.execute("""
                    UPDATE conversation_states 
                    SET state = %s, collected_data = %s, product_info = COALESCE(%s, product_info),
                        customer_id = %s, last_message_at = NOW()
                    WHERE conversation_id = %s
                """, (state, json.dumps(collected_data), product_info_json, customer_id, conversation_id))
            else:
                state_id = str(uuid.uuid4())
                cursor.execute("""
                    INSERT INTO conversation_states 
                    (id, conversation_id, customer_id, state, collected_data, product_info, last_message_at)
                    VALUES (%s, %s, %s, %s, %s, %s, NOW())
                """, (state_id, conversation_id, customer_id, state, json.dumps(collected_data), product_info_json))
            
            conn.commit()
            return True
            
        except Exception as e:
            self.logger.error(f"Error updating conversation state: {e}")
            return False
        finally:
            cursor.close()

    def clear_conversation_state(self, conversation_id: str):
        """Clear conversation state after order is complete"""
        conn = self.db._get_connection()
        if not conn:
            return
        
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM conversation_states WHERE conversation_id = %s", (conversation_id,))
            conn.commit()
            self.logger.info(f"🗑️ Cleared conversation state for {conversation_id[:20]}")
        except Exception as e:
            self.logger.error(f"Error clearing state: {e}")
        finally:
            cursor.close()

    def extract_info_with_ai(self, message_text: str, current_data: Dict) -> Dict:
        """
        Use Groq AI to extract name, phone, address from message text
        """
        import json
        
        updated_data = current_data.copy()
        
        # Clean the message text - remove [Message X]: prefixes
        clean_text = re.sub(r'\[Message \d+\]:\s*', '', message_text)
        clean_text = clean_text.replace('\n', ' ').strip()
        
        self.logger.info(f"   🤖 AI extracting from: {clean_text[:100]}...")
        
        prompt = f"""Extract customer information from this message: "{clean_text}"

    Return ONLY valid JSON in this exact format:
    {{"name": "customer name or null", "phone": "phone number or null", "address": "delivery address or null"}}

    Rules:
    - Phone: Bangladeshi format (01XXXXXXXXX or +8801XXXXXXXXX)
    - Name: Remove words like "shale", "shala", "vai", "bhai"
    - Address: The location/delivery address

    Message: {clean_text}
    JSON:"""
        
        try:
            response = self.cognitive.reply_generator.groq.get_completion(
                [{"role": "user", "content": prompt}],
                max_tokens=150,
                temperature=0.1
            )
            
            self.logger.info(f"   🤖 AI response: {response[:200]}")
            
            # Clean response
            response = response.strip()
            if response.startswith('```json'):
                response = response[7:]
            if response.startswith('```'):
                response = response[3:]
            if response.endswith('```'):
                response = response[:-3]
            
            extracted = json.loads(response)
            
            if extracted.get('name') and extracted['name'] != 'null' and not updated_data.get('name'):
                updated_data['name'] = extracted['name']
                self.logger.info(f"   🤖 AI extracted name: {updated_data['name']}")
            
            if extracted.get('phone') and extracted['phone'] != 'null' and not updated_data.get('phone'):
                updated_data['phone'] = extracted['phone']
                self.logger.info(f"   🤖 AI extracted phone: {updated_data['phone']}")
            
            if extracted.get('address') and extracted['address'] != 'null' and not updated_data.get('address'):
                updated_data['address'] = extracted['address']
                self.logger.info(f"   🤖 AI extracted address: {updated_data['address'][:50]}")
            
        except Exception as e:
            self.logger.error(f"   🤖 AI extraction failed: {e}")
            # Fallback to simple regex
            return self.extract_info_from_message_regex(message_text, current_data)
        
        return updated_data


    def extract_info_from_message_regex(self, message_text: str, current_data: Dict) -> Dict:
        """
        Fallback regex extraction method (your current code)
        """
        import re
        
        updated_data = current_data.copy()
        
        # Simple phone extraction
        if not updated_data.get('phone'):
            phone_match = re.search(r'01[3-9]\d{8}', message_text)
            if phone_match:
                updated_data['phone'] = phone_match.group()
                self.logger.info(f"   📱 Extracted phone: {updated_data['phone']}")
        
        # Simple name extraction (first line without numbers)
        if not updated_data.get('name'):
            lines = message_text.split('\n')
            for line in lines:
                line = line.strip()
                # Remove [Message X]: prefix
                line = re.sub(r'^\[Message \d+\]:\s*', '', line)
                if line and not re.search(r'\d', line) and len(line) < 50:
                    # Clean name
                    for suffix in [' shale', ' shala', ' vai', ' bhai']:
                        if line.lower().endswith(suffix):
                            line = line[:-len(suffix)].strip()
                    updated_data['name'] = line
                    self.logger.info(f"   👤 Extracted name: {updated_data['name']}")
                    break
        
        # Simple address extraction (longest remaining line)
        if not updated_data.get('address'):
            lines = message_text.split('\n')
            longest_line = ""
            for line in lines:
                line = line.strip()
                line = re.sub(r'^\[Message \d+\]:\s*', '', line)
                # Skip if it's the phone or name
                if line == updated_data.get('phone') or line == updated_data.get('name'):
                    continue
                if len(line) > len(longest_line) and len(line) > 10:
                    longest_line = line
            if longest_line:
                updated_data['address'] = longest_line
                self.logger.info(f"   📍 Extracted address: {updated_data['address'][:50]}...")
        
        return updated_data
    
    def get_existing_customer_info(self, customer_id: str, customer_name: str = None) -> Dict:
        """
        Check if customer has ordered before and return their info
        """
        conn = self.db._get_connection()
        if not conn:
            return {}
        
        cursor = conn.cursor(dictionary=True)
        try:
            # Look for previous orders from this customer
            cursor.execute("""
                SELECT customer_name, customer_phone, customer_address, product_name, product_id, product_price
                FROM customer_orders 
                WHERE customer_id = %s 
                ORDER BY order_date DESC 
                LIMIT 1
            """, (customer_id,))
            
            result = cursor.fetchone()
            
            if result:
                self.logger.info(f"📋 Found existing customer: {result['customer_name']}")
                return {
                    'name': result['customer_name'],
                    'phone': result['customer_phone'],
                    'address': result['customer_address'],
                    'last_product': {
                        'name': result.get('product_name'),
                        'id': result.get('product_id'),
                        'price': result.get('product_price', 0)
                    },
                    'is_returning': True
                }
            
            # If no order found by ID, try by name
            if customer_name:
                cursor.execute("""
                    SELECT customer_name, customer_phone, customer_address, product_name, product_id, product_price
                    FROM customer_orders 
                    WHERE customer_name LIKE %s 
                    ORDER BY order_date DESC 
                    LIMIT 1
                """, (f"%{customer_name}%",))
                
                result = cursor.fetchone()
                if result:
                    self.logger.info(f"📋 Found existing customer by name: {result['customer_name']}")
                    return {
                        'name': result['customer_name'],
                        'phone': result['customer_phone'],
                        'address': result['customer_address'],
                        'last_product': {
                            'name': result.get('product_name'),
                            'id': result.get('product_id'),
                            'price': result.get('product_price', 0)
                        },
                        'is_returning': True
                    }
            
            return {'is_returning': False}
            
        except Exception as e:
            self.logger.error(f"Error checking existing customer: {e}")
            return {'is_returning': False}
        finally:
            cursor.close()

    def extract_info_from_message(self, message_text: str, current_data: Dict) -> Dict:
        """
        Extract name, phone, address from message text
        Handles combined messages with [Message X]: format
        """
        import re
        
        updated_data = current_data.copy()
        
        # Log what we're processing
        self.logger.info(f"   📨 Extracting from: {message_text[:100]}...")
        
        # ===== METHOD 1: Split combined messages =====
        # This pattern captures the content after [Message X]: until next [Message or end of string
        combined_pattern = r'\[Message \d+\]:\s*([^\n]+)'
        individual_messages = re.findall(combined_pattern, message_text)
        
        if individual_messages:
            self.logger.info(f"   📨 Found {len(individual_messages)} individual messages")
            
            # First pass: Extract phone numbers (highest priority)
            phone_found = False
            for i, ind_msg in enumerate(individual_messages):
                ind_msg = ind_msg.strip()
                if ind_msg and not phone_found:
                    phone_match = re.search(r'01[3-9]\d{8}', ind_msg)
                    if phone_match:
                        updated_data['phone'] = phone_match.group()
                        self.logger.info(f"   📱 Extracted phone: {updated_data['phone']}")
                        phone_found = True
                        break
            
            # Second pass: Extract name (short, no digits, no address keywords)
            name_found = False
            address_keywords = ['bag', 'bari', 'road', 'street', 'lane', 'dhaka', 
                            'uttara', 'gulshan', 'banani', 'mirpur', 'dhanmondi',
                            'shonirakhra', 'paterbag', 'house', 'apartment', 'shonir', 'pater']
            
            for i, ind_msg in enumerate(individual_messages):
                ind_msg = ind_msg.strip()
                if ind_msg and not name_found and not phone_found:
                    # Skip if it's the phone message
                    if re.search(r'01[3-9]\d{8}', ind_msg):
                        continue
                    
                    has_digits = bool(re.search(r'\d', ind_msg))
                    is_address = any(keyword in ind_msg.lower() for keyword in address_keywords)
                    
                    # Name is typically 2-30 chars, no digits, not an address
                    if not has_digits and not is_address and 2 <= len(ind_msg) <= 50:
                        # Clean name - remove "shale", "shala", "vai", "bhai"
                        name = ind_msg
                        for suffix in [' shale', ' shala', ' vai', ' bhai', ' ভাই', ' শালা']:
                            if name.lower().endswith(suffix):
                                name = name[:-len(suffix)].strip()
                        updated_data['name'] = name
                        self.logger.info(f"   👤 Extracted name: {updated_data['name']}")
                        name_found = True
            
            # Third pass: Extract address (remaining messages not used for phone/name)
            address_found = False
            for i, ind_msg in enumerate(individual_messages):
                ind_msg = ind_msg.strip()
                if ind_msg and not address_found:
                    # Skip if this message was used for phone
                    if updated_data.get('phone') and re.search(r'01[3-9]\d{8}', ind_msg):
                        continue
                    # Skip if this message was used for name
                    if updated_data.get('name') and ind_msg == updated_data['name']:
                        continue
                    
                    # This is likely the address
                    if len(ind_msg) > 5:
                        updated_data['address'] = ind_msg
                        self.logger.info(f"   📍 Extracted address: {updated_data['address'][:50]}...")
                        address_found = True
        else:
            # Single message handling
            self.logger.info(f"   📨 Single message: '{message_text[:50]}...'")
            
            # Extract phone
            if not updated_data.get('phone'):
                phone_match = re.search(r'01[3-9]\d{8}', message_text)
                if phone_match:
                    updated_data['phone'] = phone_match.group()
                    self.logger.info(f"   📱 Extracted phone: {updated_data['phone']}")
            
            # Extract name
            if not updated_data.get('name'):
                has_digits = bool(re.search(r'\d', message_text))
                address_keywords = ['bag', 'bari', 'road', 'street', 'dhaka', 'uttara']
                is_address = any(keyword in message_text.lower() for keyword in address_keywords)
                
                if not has_digits and not is_address and len(message_text) < 50:
                    updated_data['name'] = message_text.strip()
                    self.logger.info(f"   👤 Extracted name: {updated_data['name']}")
            
            # Extract address
            if not updated_data.get('address') and len(message_text) > 10:
                updated_data['address'] = message_text.strip()
                self.logger.info(f"   📍 Extracted address: {updated_data['address'][:50]}...")
        
        # Log final result
        self.logger.info(f"   📦 Final: name={updated_data.get('name')}, phone={updated_data.get('phone')}, address={updated_data.get('address', '')[:50] if updated_data.get('address') else 'None'}")
        
        return updated_data

    def check_complete_order_info(self, collected_data: Dict) -> tuple:
        """
        Check if we have all required order information
        
        Returns:
            (is_complete, missing_fields)
        """
        required = ['name', 'phone', 'address']
        missing = [field for field in required if not collected_data.get(field)]
        
        # Validate phone number format
        if collected_data.get('phone'):
            import re
            phone = collected_data['phone']
            if not re.match(r'^01[3-9]\d{8}$|^\+8801[3-9]\d{8}$|^008801[3-9]\d{8}$', phone):
                # Invalid phone format - still consider it as phone but log warning
                self.logger.warning(f"   ⚠️ Phone number may be invalid: {phone}")
        
        return len(missing) == 0, missing

    def save_order_from_conversation(self, customer_name: str, customer_id: str, 
                                    phone: str, address: str, product_info: Dict,
                                    conversation_id: str, quantity: int = 1, 
                                    delivery_charge: int = 70) -> Dict:
        """
        Save order information from customer conversation
        """
        conn = self.db._get_connection()
        if not conn:
            return {'success': False, 'error': 'Database connection failed'}
        
        cursor = conn.cursor()
        try:
            # Generate unique order number
            order_number = f"MF-{datetime.now().strftime('%Y%m%d')}-{str(uuid.uuid4())[:8].upper()}"
            order_id = str(uuid.uuid4())
            
            product_name = product_info.get('name') or product_info.get('product_name', 'Unknown')
            product_id = product_info.get('id') or product_info.get('product_id')
            product_price = product_info.get('price', 0)
            subtotal = product_price * quantity
            total_amount = subtotal + delivery_charge
            
            # Check if table has the new columns, if not, use old format
            cursor.execute("""
                INSERT INTO customer_orders 
                (id, order_number, customer_name, customer_id, customer_phone, 
                customer_address, product_name, product_id, product_price, 
                quantity, delivery_charge, subtotal, total_amount, order_status, 
                conversation_id, order_date)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
            """, (
                order_id, order_number, customer_name, customer_id, phone,
                address, product_name, product_id, product_price,
                quantity, delivery_charge, subtotal, total_amount, 'pending', conversation_id
            ))
            
            conn.commit()
            self.logger.info(f"✅ Order saved: {order_number} - {customer_name} - {product_name} x{quantity} - {total_amount} Taka (incl. {delivery_charge} delivery)")
            
            return {
                'success': True,
                'order_id': order_id,
                'order_number': order_number,
                'customer_name': customer_name,
                'product_name': product_name,
                'quantity': quantity,
                'subtotal': subtotal,
                'delivery_charge': delivery_charge,
                'total_amount': total_amount,
                'status': 'pending'
            }
            
        except Exception as e:
            self.logger.error(f"Error saving order: {e}")
            conn.rollback()
            return {'success': False, 'error': str(e)}
        finally:
            cursor.close()

    def _notify_order_received(self, customer_name: str, product_info: Dict, reply_text: str):
        """Notify admin about new order"""
        product_name = product_info.get('name') or product_info.get('product_name', 'Unknown')
        product_price = product_info.get('price', 0)
        
        notification = f"""
    📦 **নতুন অর্ডার প্রাপ্ত!**

    **গ্রাহক:** {customer_name}
    **পণ্য:** {product_name}
    **মূল্য:** {int(product_price)} টাকা

    ✅ অর্ডারের তথ্য সংরক্ষিত হয়েছে।
    """
        
        spoken = f"New order received from {customer_name} for {product_name}"
        
        if self.notification_callback:
            self.notification_callback(notification, {
                'type': 'order_received',
                'customer': customer_name,
                'product': product_name,
                'spoken': spoken
            })


    def _process_new_message(self, message: Dict, account: Dict, page_id: str):
        """Process a new message - WITH CONVERSATION MEMORY & BANGLA LANGUAGE SUPPORT"""
        
        original_text = message.get('text', '')
        sender_name = message.get('from_name', 'Someone')
        sender_id = message.get('from_id')
        message_id = message.get('id')
        conversation_id = message.get('conversation_id')
        
        logger.info(f"💬 New message from {sender_name}: '{original_text[:50]}...'")
        logger.info(f"   conv_id: {conversation_id[:20]}..., msg_id: {message_id[:20]}...")
        
        # ===== STEP 0: BANGLA/BANGLISH TO ENGLISH CONVERSION =====
        lang_result = self.bangla_engine.process_incoming(original_text)
        message_text = lang_result['english']
        
        logger.info(f"   🌐 Detected: {lang_result['detected_language']}, Tone: {lang_result['tone']}")
        logger.info(f"   📧 English: {message_text[:50]}...")
        
        # Store original language info for response
        original_lang_info = {
            'detected_language': lang_result['detected_language'],
            'tone': lang_result['tone'],
            'needs_translation': lang_result['needs_translation']
        }
        # =========================================================
        
        # ===== STEP 1: GET CONVERSATION HISTORY =====
        history = self._get_conversation_history(conversation_id, limit=20)
        
        if history:
            logger.info(f"📜 Found {len(history)} previous messages in this conversation")
            for h in history[-3:]:
                logger.info(f"   📝 Previous: {h.get('message_text', '')[:50]}...")
                logger.info(f"   💬 Replied: {h.get('reply_text', '')[:50]}...")
        # ===========================================
        
        # ===== STEP 2: SAVE TO DATABASE IMMEDIATELY =====
        self._save_message_to_db(message, account, replied=False, reply_text=None)
        logger.info(f"💾 Message {message_id[:20]} saved to DB (processing...)")
        
        # ===== DEBUG: Print recent messages in this conversation =====
        logger.info(f"   🔍 Checking recent messages in conversation {conversation_id[:20]}...")
        conn = self.db._get_connection()
        if conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("""
                    SELECT id, message_text, has_images, created_at, sender_id, embedding
                    FROM business_messages 
                    WHERE conversation_id = %s 
                    ORDER BY created_at DESC 
                    LIMIT 10
                """, (conversation_id,))
                recent_msgs = cursor.fetchall()
                logger.info(f"   📋 Last {len(recent_msgs)} messages in DB:")
                for msg in recent_msgs[:5]:
                    is_customer = "👤 Customer" if msg['sender_id'] != page_id else "🤖 Page"
                    has_embedding = "✅" if msg.get('embedding') else "❌"
                    logger.info(f"      {msg['created_at']} - {is_customer}: '{msg['message_text'][:40]}' (img: {msg['has_images']}, emb: {has_embedding})")
            except Exception as e:
                logger.error(f"Debug error: {e}")
            finally:
                cursor.close()
        # ===========================================
        
        # ===== STEP 3: Analyze intent (with English text) =====
        try:
            analysis = self.cognitive.analyze_comment(message_text)
        except Exception as e:
            logger.error(f"Analysis error: {e}")
            analysis = {'intent': 'general', 'sentiment': 0}

        # ===== STEP 3.5: CHECK FOR CATALOG / NEW PRODUCTS QUERIES =====
        # This must come BEFORE order detection and product finding

        # Check if customer is asking about catalog or new products
        query_type = self.detect_catalog_query(original_text)

        if query_type:
            logger.info(f"   📋 Customer asking for: {query_type}")
            
            # SIMPLE REPLY FOR ALL QUERIES - Already in Bangla, NO translation needed
            reply_text = """দয়া করে আমাদের ফেসবুক পেইজ এবং ওয়েবসাইট চেক করুন:

        📱 ফেসবুক পেইজ: facebook.com/mindfuel
        🌐 ওয়েবসাইট: mindfuel.com.bd

        আপনি কোন প্রোডাক্ট পছন্দ করলে, শুধু ছবি পাঠিয়ে দিন। আমি সব কিছু জানিয়ে দিতে পারব - স্টক আছে কিনা, দাম কত।"""
            
            # Send DIRECTLY - NO translation (already in Bangla)
            success = self._post_message_reply(sender_id, reply_text, page_id, account.get('account_id'))
            if success:
                self._update_message_reply(message_id, replied=True, reply_text=reply_text)
                self._notify_message_replied_bilingual(sender_name, original_text, reply_text, analysis, original_lang_info)
            return  # Exit early - don't process further
    
        
        # ===== STEP 4: SPECIAL HANDLERS FIRST (BEFORE product finding) =====
        message_lower = message_text.lower()
        
        # ===== SPECIAL HANDLE 1: STATE-BASED ORDER COLLECTION =====
        # Check if we're already in the middle of collecting order details
        conversation_state = self.get_conversation_state(conversation_id)

        if conversation_state['state'] == 'awaiting_order_details':
            logger.info(f"   🔄 In order collection state for conversation {conversation_id[:20]}...")
            
            # Get product info from state
            product_info = conversation_state.get('product_info', {})
            
            if not product_info:
                # Try to find product from conversation
                product_info = self._find_product_from_conversation_context(conversation_id, message_text)
            
            if product_info:
                # Get current collected data
                collected_data = conversation_state.get('collected_data', {})
                
                # Extract info from this message
                collected_data = self.extract_info_with_ai(original_text, collected_data)
                
                # Update state with new collected data
                self.update_conversation_state(
                    conversation_id=conversation_id,
                    customer_id=sender_id,
                    state='awaiting_order_details',
                    collected_data=collected_data,
                    product_info=product_info
                )
                
                # Check if we have all info
                is_complete, missing = self.check_complete_order_info(collected_data)
                
                if is_complete:
                    # All information collected - save order
                    result = self.save_order_from_conversation(
                        customer_name=collected_data['name'],
                        customer_id=sender_id,
                        phone=collected_data['phone'],
                        address=collected_data['address'],
                        product_info=product_info,
                        conversation_id=conversation_id
                    )
                    
                    if result['success']:
                        product_name = product_info.get('name') or product_info.get('product_name', 'পণ্য')
                        product_price = product_info.get('price', 0)
                        
                        reply = f"""✅ আপনার অর্ডার নিশ্চিত করা হয়েছে!

                    📦 অর্ডার নম্বর: {result['order_number']}
                    📝 পণ্য: {product_name}
                    💰 মোট টাকা: {int(result['total_amount'])} টাকা

                    📌 আপনার তথ্য:
                    নাম: {collected_data['name']}
                    ফোন: {collected_data['phone']}
                    ঠিকানা: {collected_data['address']}

                    আমরা শীঘ্রই আপনার অর্ডার প্রসেস করব এবং আপডেট জানাবো।

                    ধন্যবাদ! 🙏"""
                        
                        # Clear conversation state
                        self.clear_conversation_state(conversation_id)
                        
                        # Send confirmation DIRECTLY - NO translation (already in Bangla)
                        success = self._post_message_reply(sender_id, reply, page_id, account.get('account_id'))
                        if success:
                            self._update_message_reply(message_id, replied=True, reply_text=reply)
                            self._notify_order_received(collected_data['name'], product_info, reply)
                        return  # Exit early
                    else:
                        reply = "❌ দুঃখিত, আপনার অর্ডার সংরক্ষণ করতে সমস্যা হয়েছে। অনুগ্রহ করে আবার চেষ্টা করুন।"
                        self.clear_conversation_state(conversation_id)
                else:
                    # Still missing information - ask for missing fields
                    missing_text = {
                        'name': '📌 আপনার পুরো নাম',
                        'phone': '📌 আপনার ফোন নম্বর (যেমন: 017XXXXXXXX)',
                        'address': '📌 আপনার ডেলিভারির ঠিকানা'
                    }
                    
                    # Check which fields are still missing
                    missing_fields = [missing_text[field] for field in missing if not collected_data.get(field)]
                    
                    if len(missing_fields) == 1:
                        reply = f"আপনার অর্ডার সম্পূর্ণ করতে, অনুগ্রহ করে দিন:\n\n{missing_fields[0]}"
                    else:
                        reply = "আপনার অর্ডার সম্পূর্ণ করতে, অনুগ্রহ করে দিন:\n\n"
                        reply += "\n".join(missing_fields)
                    
                    reply += "\n\nআপনি একসাথে বা আলাদাভাবে তথ্য দিতে পারেন।"
                    
                    # Send request for missing info
                    final_reply = self.bangla_engine.process_outgoing(reply, original_lang_info.get('tone', 'neutral'), 'bangla')
                    success = self._post_message_reply(sender_id, final_reply, page_id, account.get('account_id'))
                    if success:
                        self._update_message_reply(message_id, replied=True, reply_text=final_reply)
                    return  # Exit early
        
        # ===== SPECIAL HANDLE 2: Direct order request ("order korte chai", "kinbo", etc.) =====
        direct_order_keywords = [
            'order korte chai', 'order করতে চাই', 'kinbo', 'নিবো', 'চাই', 
            'want to order', 'order korte', 'order করতে', 'অর্ডার করতে চাই',
            'order korbo', 'অর্ডার করব', 'kinte chai', 'কিনতে চাই',
            'lagbe', 'লাগবে', 'need', 'দরকার', 'chai', 'চাই',
            'same product', 'same ta', 'same টা', 'abar', 'আবার',
            'ta lagbe', 'টা লাগবে', 'piece lagbe', 'পিস লাগবে'
        ]

        if any(keyword in message_lower for keyword in direct_order_keywords):
            if conversation_id:
                logger.info(f"   🔍 Customer wants to order directly - finding product from conversation...")
                
                # Check if customer wants same product as before
                wants_same_product = self.detect_same_product_request(original_text)
                
                # Extract quantity
                quantity = self.extract_quantity_from_message(original_text)
                
                product_info = None
                
                if wants_same_product:
                    # Get last ordered product for this customer
                    existing = self.get_existing_customer_info(sender_id, sender_name)
                    if existing.get('is_returning') and existing.get('last_product'):
                        product_info = {
                            'name': existing['last_product']['name'],
                            'product_id': existing['last_product']['id'],
                            'price': existing['last_product']['price'],
                            'from_last_order': True
                        }
                        logger.info(f"   📦 Using last ordered product: {product_info['name']}")
                
                # If not same product request, find from conversation
                if not product_info:
                    product_info = self._find_product_from_conversation_context(conversation_id, message_text)
                
                if product_info:
                    product_name = product_info.get('name') or product_info.get('product_name', 'this product')
                    product_price = product_info.get('price', 0)
                    base_total = product_price * quantity
                    total_with_delivery = base_total + self.DELIVERY_CHARGE
                    
                    name = sender_name.split()[0] if ' ' in sender_name else sender_name
                    
                    # Check if returning customer
                    existing_info = self.get_existing_customer_info(sender_id, sender_name)
                    
                    if existing_info.get('is_returning'):
                        # Returning customer - save order directly
                        result = self.save_order_from_conversation(
                            customer_name=existing_info['name'],
                            customer_id=sender_id,
                            phone=existing_info['phone'],
                            address=existing_info['address'],
                            product_info=product_info,
                            conversation_id=conversation_id,
                            quantity=quantity,
                            delivery_charge=self.DELIVERY_CHARGE
                        )
                        
                        if result['success']:
                            quantity_text = f" ({quantity}টি)" if quantity > 1 else ""
                            reply = f"""✅ স্বাগতম! আপনার অর্ডার নিশ্চিত করা হয়েছে!

📦 অর্ডার নম্বর: {result['order_number']}
📝 পণ্য: {product_name}{quantity_text}
💰 পণ্যের মূল্য: {int(base_total)} টাকা
🚚 ডেলিভারি চার্জ: {self.DELIVERY_CHARGE} টাকা
💵 মোট টাকা: {int(total_with_delivery)} টাকা

📌 আপনার সংরক্ষিত তথ্য:
নাম: {existing_info['name']}
ফোন: {existing_info['phone']}
ঠিকানা: {existing_info['address']}

আমরা শীঘ্রই আপনার অর্ডার প্রসেস করব।

ধন্যবাদ! 🙏"""
                            
                            success = self._post_message_reply(sender_id, reply, page_id, account.get('account_id'))
                            if success:
                                self._update_message_reply(message_id, replied=True, reply_text=reply)
                                self._notify_order_received(existing_info['name'], product_info, reply)
                            return
                    else:
                        # New customer - ask for details with quantity info
                        quantity_text = f" {quantity}টি" if quantity > 1 else ""
                        self.update_conversation_state(
                            conversation_id=conversation_id,
                            customer_id=sender_id,
                            state='awaiting_order_details',
                            collected_data={'quantity': quantity, 'product_info': product_info},
                            product_info=product_info
                        )
                        
                        suggested_reply = f"ধন্যবাদ {name}! **{product_name}**{quantity_text} ({int(base_total)} টাকা + ডেলিভারি {self.DELIVERY_CHARGE} টাকা = {int(total_with_delivery)} টাকা) অর্ডার করতে, অনুগ্রহ করে আপনার তথ্য শেয়ার করুন:\n\n📌 পুরো নাম\n📌 ডেলিভারির ঠিকানা\n📌 ফোন নম্বর"
                        
                        success = self._post_message_reply(sender_id, suggested_reply, page_id, account.get('account_id'))
                        if success:
                            self._update_message_reply(message_id, replied=True, reply_text=suggested_reply)
                            self._notify_message_replied_bilingual(sender_name, original_text, suggested_reply, analysis, original_lang_info)
                        return
        
                
        # ===== SPECIAL HANDLE 3: Customer saying "ji" (yes to order) =====
        is_yes_response = any(word in message_lower for word in ['ji', 'হ্যাঁ', 'yes', 'ha', 'হ্যা', 'ok', 'ঠিক আছে', 'thik ache'])

        if is_yes_response and conversation_id:
            if history and len(history) > 0:
                last_reply = history[-1].get('reply_text', '').lower()
                order_keywords = [
                    'would you like to order', 
                    'অর্ডার করতে চান',
                    'do you want to order',
                    'order this',
                    'কিনতে চান',
                    'অর্ডার করবেন',
                    'আপনি কি অর্ডার করতে চান'
                ]
                
                if any(keyword in last_reply for keyword in order_keywords):
                    logger.info(f"   🔍 Customer said YES to order - finding product from conversation...")
                    product_info = self._find_product_from_conversation_context(conversation_id, message_text)
                    
                    if product_info:
                        product_name = product_info.get('name') or product_info.get('product_name', 'this product')
                        product_price = product_info.get('price', 0)
                        name = sender_name.split()[0] if ' ' in sender_name else sender_name
                        
                        # ===== CHECK IF RETURNING CUSTOMER =====
                        existing_info = self.get_existing_customer_info(sender_id, sender_name)
                        
                        if existing_info.get('is_returning'):
                            # Returning customer - save order directly
                            result = self.save_order_from_conversation(
                                customer_name=existing_info['name'],
                                customer_id=sender_id,
                                phone=existing_info['phone'],
                                address=existing_info['address'],
                                product_info=product_info,
                                conversation_id=conversation_id
                            )
                            
                            if result['success']:
                                reply = f"""✅ পুনরায় স্বাগতম! আপনার অর্ডার নিশ্চিত করা হয়েছে!

        📦 অর্ডার নম্বর: {result['order_number']}
        📝 পণ্য: {product_name}
        💰 মোট টাকা: {int(product_price)} টাকা

        📌 আপনার সংরক্ষিত তথ্য:
        নাম: {existing_info['name']}
        ফোন: {existing_info['phone']}
        ঠিকানা: {existing_info['address']}

        আমরা শীঘ্রই আপনার অর্ডার প্রসেস করব।

        ধন্যবাদ! 🙏"""
                                
                                success = self._post_message_reply(sender_id, reply, page_id, account.get('account_id'))
                                if success:
                                    self._update_message_reply(message_id, replied=True, reply_text=reply)
                                    self._notify_order_received(existing_info['name'], product_info, reply)
                                return
                        else:
                            # New customer - ask for details
                            self.update_conversation_state(
                                conversation_id=conversation_id,
                                customer_id=sender_id,
                                state='awaiting_order_details',
                                collected_data={},
                                product_info=product_info
                            )
                            
                            suggested_reply = f"ধন্যবাদ {name}! **{product_name}** ({int(product_price)} টাকা) অর্ডার করতে, অনুগ্রহ করে আপনার শেয়ার করুন:\n\n📌 পুরো নাম\n📌 ডেলিভারির ঠিকানা\n📌 ফোন নম্বর"
                            
                            success = self._post_message_reply(sender_id, suggested_reply, page_id, account.get('account_id'))
                            if success:
                                self._update_message_reply(message_id, replied=True, reply_text=suggested_reply)
                                self._notify_message_replied_bilingual(sender_name, original_text, suggested_reply, analysis, original_lang_info)
                            return
                
        # ===== SPECIAL HANDLE 4: Customer saying "bolen" (tell me price) =====
        if any(word in message_lower for word in ['ji bolen', 'bolen', 'বলেন', 'tell me', 'হ্যাঁ বলুন', 'হ্যাঁ বল']):
            # This is a response to "do you want to know the price?"
            if conversation_id:
                product_info = self._find_product_from_conversation_context(conversation_id, message_text)
                if product_info:
                    product_name = product_info.get('name') or product_info.get('product_name', 'this product')
                    product_price = product_info.get('price', 0)
                    
                    if product_price > 0:
                        suggested_reply = f"{product_name} costs {int(product_price)} Taka. Would you like to order this?"
                        logger.info(f"   💬 Customer said 'bolen' - giving price: {suggested_reply}")
                    else:
                        suggested_reply = f"Let me check the price for {product_name}. Please wait a moment."
                    
                    # Translate to Bangla and send
                    final_reply = self.bangla_engine.process_outgoing(
                        suggested_reply,
                        original_lang_info.get('tone', 'neutral'),
                        'bangla'
                    )
                    
                    success = self._post_message_reply(sender_id, final_reply, page_id, account.get('account_id'))
                    if success:
                        self._update_message_reply(message_id, replied=True, reply_text=final_reply)
                        self._notify_message_replied_bilingual(sender_name, original_text, final_reply, analysis, original_lang_info)
                    return  # Exit early
        
        # ===== STEP 5: Regular product finding (only if not already handled) =====
        customer_history = []
        product_info = None

        if sender_id:
            customer_history = self.cognitive.customer_memory.get_customer_history(sender_id)

        # First try to find product in text
        product_info = self.cognitive.product_manager.find_product_in_text(message_text)

        # ===== CHECK IF CUSTOMER IS ASKING ABOUT A PRODUCT =====
        is_product_query = any(word in message_lower for word in [
            'price', 'dam', 'koto', 'cost', 'color', 'colour', 'rang',
            'stock', 'available', 'ase', 'ache', 'have', 'kinbo', 'order',
            'aita', 'এটা', 'এইটা', 'ki', 'কি', 'kita', 'kemon', 'kivabe'
        ])

        logger.info(f"   🔍 Is product query: {is_product_query}, Has product_info: {product_info is not None}")

        # ===== STEP 5B: If product query, check recent images in conversation =====
        if is_product_query and not product_info and conversation_id:
            logger.info(f"   🔍 Product query detected! Checking images in conversation history...")
            
            conn = self.db._get_connection()
            if conn:
                cursor = conn.cursor(dictionary=True)
                try:
                    cursor.execute("""
                        SELECT id, embedding, created_at, image_urls, product_matches
                        FROM business_messages 
                        WHERE conversation_id = %s 
                        AND has_images = TRUE
                        AND sender_id != %s
                        ORDER BY created_at DESC
                        LIMIT 1
                    """, (conversation_id, page_id))
                    
                    recent_image = cursor.fetchone()
                    
                    if recent_image:
                        logger.info(f"   📸 Found image from {recent_image['created_at']} (NO TIME LIMIT)")
                        logger.info(f"   📸 Has embedding: {recent_image['embedding'] is not None}")
                        logger.info(f"   📸 Has product_matches: {recent_image['product_matches'] is not None}")
                        
                        if recent_image.get('product_matches'):
                            try:
                                matches = json.loads(recent_image['product_matches'])
                                if matches and len(matches) > 0:
                                    product_info = matches[0]
                                    logger.info(f"   ✅ Using cached product match: {product_info.get('product_name')} (confidence: {product_info.get('confidence', 0):.1%})")
                            except Exception as e:
                                logger.error(f"Error parsing product_matches: {e}")
                        
                        if not product_info and recent_image.get('embedding'):
                            logger.info(f"   🔍 Using embedding to find product...")
                            try:
                                image_embedding = np.array(json.loads(recent_image['embedding']))
                                
                                cursor.execute("""
                                    SELECT id, name, price, stock, color, embedding
                                    FROM products 
                                    WHERE embedding IS NOT NULL
                                """)
                                products = cursor.fetchall()
                                
                                best_match = None
                                best_similarity = 0
                                
                                for prod in products:
                                    prod_embedding = np.array(json.loads(prod['embedding']))
                                    similarity = np.dot(image_embedding, prod_embedding) / (np.linalg.norm(image_embedding) * np.linalg.norm(prod_embedding))
                                    
                                    if similarity > best_similarity and similarity > 0.70:
                                        best_similarity = similarity
                                        best_match = prod
                                
                                if best_match:
                                    product_info = {
                                        'product_name': best_match['name'],
                                        'product_id': best_match['id'],
                                        'price': best_match['price'] or 0,
                                        'color': best_match['color'] or '',
                                        'stock': best_match['stock'] or 0,
                                        'confidence': best_similarity
                                    }
                                    logger.info(f"   ✅ Found product from image: {best_match['name']} (price: {product_info['price']} Taka)")
                            except Exception as e:
                                logger.error(f"Error processing embedding: {e}")
                    else:
                        logger.info(f"   📸 No image found in conversation history")
                        
                except Exception as e:
                    logger.error(f"Error finding product from image: {e}")
                finally:
                    cursor.close()

        # ===== STEP 6: Generate reply WITH context =====
        try:
            suggested_reply = self._generate_reply_with_context(
                message_text, sender_name, product_info, customer_history, history
            )
            logger.info(f"   💬 Suggested reply (English): {suggested_reply[:100]}...")
        except Exception as e:
            logger.error(f"Reply generation error: {e}")
            suggested_reply = f"Thanks for your message, {sender_name}! We'll get back to you soon."
        
        # ===== STEP 7: Record customer interaction =====
        if sender_id:
            try:
                self.cognitive.customer_memory.record_interaction(
                    sender_id, 'message', original_text, analysis.get('sentiment', 0)
                )
            except Exception as e:
                logger.error(f"Customer recording error: {e}")
        
        # ===== STEP 8: ALWAYS convert reply to Bangla =====
        final_reply = self.bangla_engine.process_outgoing(
            suggested_reply,
            original_lang_info.get('tone', 'neutral'),
            'bangla'
        )
        logger.info(f"   📝 Final Bangla reply: {final_reply[:100]}...")
        
        # ===== STEP 9: AUTO POST THE REPLY =====
        if final_reply:
            success = self._post_message_reply(sender_id, final_reply, page_id, account.get('account_id'))
            
            if success:
                self._update_message_reply(message_id, replied=True, reply_text=final_reply)
                self._notify_message_replied_bilingual(sender_name, original_text, final_reply, analysis, original_lang_info)
            else:
                self._update_message_reply(message_id, replied=False, error=True)
                self._notify_failed_reply(sender_name, original_text, 'message')
        else:
            fallback = f"Thanks for your message, {sender_name}! We'll get back to you soon."
            fallback = self.bangla_engine.process_outgoing(fallback, original_lang_info.get('tone', 'neutral'), 'bangla')
            
            success = self._post_message_reply(sender_id, fallback, page_id, account.get('account_id'))
            if success:
                self._update_message_reply(message_id, replied=True, reply_text=fallback)
                self._notify_message_replied_bilingual(sender_name, original_text, fallback, analysis, original_lang_info)

    def _update_message_reply(self, message_id: str, replied: bool, reply_text: str = None, error: bool = False):
        """Update message reply status in database after sending reply"""
        conn = self.db._get_connection()
        if not conn:
            return
        
        cursor = conn.cursor()
        try:
            if replied and reply_text:
                cursor.execute("""
                    UPDATE business_messages 
                    SET replied = %s, reply_text = %s, auto_replied = %s, replied_at = NOW()
                    WHERE id = %s
                """, (replied, reply_text, True, message_id))
            else:
                cursor.execute("""
                    UPDATE business_messages 
                    SET replied = %s, error = %s
                    WHERE id = %s
                """, (replied, error, message_id))
            
            conn.commit()
            logger.info(f"💾 Message {message_id[:20]} updated: replied={replied}")
        except Exception as e:
            logger.error(f"Error updating message: {e}")
        finally:
            cursor.close()


    def _fetch_recent_messages(self, page_id: str, account_id: str) -> List[Dict]:
        """Fetch ALL messages from last 24 hours (including images and page replies)"""
        connector = self.business_engine.connectors.get(account_id)
        if not connector:
            return []
        
        access_token = connector.access_tokens.get(page_id)
        if not access_token:
            return []
        
        twenty_four_hours_ago = datetime.now().timestamp() - 86400
        
        url = f"https://graph.facebook.com/v18.0/{page_id}/conversations"
        params = {
            'access_token': access_token,
            'fields': 'id,messages{id,message,created_time,from,attachments{image_data,url,file_url,mime_type}}',
            'limit': 30
        }
        
        try:
            response = requests.get(url, params=params, timeout=30)
            if response.status_code == 200:
                data = response.json()
                messages = []
                
                for conv in data.get('data', []):
                    conversation_id = conv.get('id')
                    conv_messages = conv.get('messages', {}).get('data', [])
                    
                    for msg in conv_messages:
                        from_data = msg.get('from', {})
                        created_time = msg.get('created_time')
                        
                        if created_time:
                            try:
                                msg_time = datetime.fromisoformat(created_time.replace('Z', '+00:00'))
                                
                                if msg_time.timestamp() >= twenty_four_hours_ago:
                                    # Extract images from attachments
                                    attachments = msg.get('attachments', {}).get('data', [])
                                    image_urls = []
                                    
                                    for att in attachments:
                                        if 'image_data' in att:
                                            img_url = att['image_data'].get('url')
                                            if img_url:
                                                image_urls.append(img_url)
                                    
                                    messages.append({
                                        'id': msg.get('id'),
                                        'conversation_id': conversation_id,
                                        'text': msg.get('message', ''),
                                        'from_name': from_data.get('name', 'Anonymous'),
                                        'from_id': from_data.get('id'),
                                        'created_time': created_time,
                                        'timestamp': msg_time.timestamp(),
                                        'image_urls': image_urls,
                                        'has_image': len(image_urls) > 0
                                    })
                            except Exception as e:
                                logger.debug(f"Time parse error: {e}")
                                pass
                
                messages.sort(key=lambda x: x.get('timestamp', 0))
                logger.info(f"💬 Found {len(messages)} messages ({sum(1 for m in messages if m['has_image'])} with images)")
                return messages
            else:
                logger.error(f"Facebook API error: {response.status_code}")
                return []
                
        except Exception as e:
            logger.error(f"Error fetching messages: {e}")
            return []
    
    def process_existing_messages(self):
        """Process messages that exist before monitor starts (only last 24 hours)"""
        logger.info("📋 Processing existing messages from last 24 hours...")
        
        accounts = self.business_engine.get_accounts()
        
        if not accounts:
            logger.warning("⚠️ No business accounts found. Skipping existing messages processing.")
            return
        
        facebook_accounts = [a for a in accounts if a.get('platform') == 'facebook']
        
        if not facebook_accounts:
            logger.warning("⚠️ No Facebook accounts found. Skipping existing messages processing.")
            return
        
        twenty_four_hours_ago = datetime.now().timestamp() - 86400
        
        for account in facebook_accounts:
            account_id = account.get('account_id')
            page_id = account.get('credentials', {}).get('page_id')
            
            if not page_id:
                continue
            
            # Get messages from last 24 hours only
            messages = self._fetch_recent_messages(page_id, account_id)
            
            logger.info(f"📊 Found {len(messages)} messages from last 24 hours to process")
            
            for message in messages:
                message_id = message.get('id')
                conversation_id = message.get('conversation_id')
                created_time = message.get('created_time')
                
                if not message_id or not conversation_id:
                    continue
                
                # Double-check age
                if created_time:
                    try:
                        msg_time = datetime.fromisoformat(created_time.replace('Z', '+00:00'))
                        if msg_time.timestamp() < twenty_four_hours_ago:
                            logger.debug(f"⏭️ Skipping old message outside 24h window")
                            continue
                    except:
                        pass
                
                if message_id in self.processed_message_ids:
                    continue
                

                if self._is_message_replied(conversation_id, message.get('text', '')):
                    logger.info(f"⏭️ Message already replied in conversation {conversation_id[:20]}, skipping...")
                    self.processed_message_ids.add(message_id)
                    continue
                
                logger.info(f"🆕 Processing new conversation from {message.get('from_name')}")
                self.processed_message_ids.add(message_id)
                self._process_new_message(message, account, page_id)
        
        logger.info("✅ Existing messages processed")
    

    def _is_message_replied(self, conversation_id: str, message_text: str) -> bool:
        """
        Check if this EXACT message text has been replied to in this conversation
        
        Args:
            conversation_id: Facebook conversation ID
            message_text: The message content
        
        Returns:
            True if this exact message in this conversation has been replied to
        """
        if not conversation_id:
            return False
        
        conn = self.db._get_connection()
        if not conn:
            return False
        
        cursor = conn.cursor()
        try:
            # For messages with text
            if message_text and message_text.strip():
                cursor.execute("""
                    SELECT id FROM business_messages 
                    WHERE conversation_id = %s 
                    AND message_text = %s 
                    AND replied = TRUE
                    LIMIT 1
                """, (conversation_id, message_text[:500]))
            else:
                # For empty messages (images only), check by conversation + has_images
                cursor.execute("""
                    SELECT id FROM business_messages 
                    WHERE conversation_id = %s 
                    AND has_images = TRUE
                    AND replied = TRUE
                    ORDER BY created_at DESC
                    LIMIT 1
                """, (conversation_id,))
            
            result = cursor.fetchone()
            
            while cursor.nextset():
                pass
            
            if result:
                logger.info(f"   📌 Found existing reply in conversation {conversation_id[:20]} for this message")
            
            return result is not None
            
        except Exception as e:
            logger.error(f"Error checking replied status: {e}")
            return False
        finally:
            cursor.close()


    def _post_message_reply(self, recipient_id: str, reply_text: str, page_id: str, account_id: str) -> bool:
        """Post reply to Facebook message using recipient ID"""
        connector = self.business_engine.connectors.get(account_id)
        if not connector:
            logger.error(f"No connector for account {account_id}")
            return False
        
        access_token = connector.access_tokens.get(page_id)
        if not access_token:
            logger.error(f"No access token for page {page_id}")
            return False
        
        url = f"https://graph.facebook.com/v18.0/me/messages"
        data = {
            'access_token': access_token,
            'recipient': {'id': recipient_id},
            'message': {'text': reply_text}
        }
        
        try:
            response = requests.post(url, json=data, timeout=30)
            if response.status_code == 200:
                logger.info(f"✅ Reply sent to {recipient_id[:20]}...")
                return True
            else:
                logger.error(f"Failed to send message reply: {response.text}")
                return False
        except Exception as e:
            logger.error(f"Error sending message reply: {e}")
            return False


    # ============================================================================
    # NOTIFICATIONS (Inform only, don't ask)
    # ============================================================================
    
    def _notify_comment_replied(self, commenter_name: str, original_text: str, reply_text: str, analysis: Dict):
        """Notify user that a reply was automatically sent"""
        
        intent = analysis.get('intent', 'general')
        sentiment = analysis.get('sentiment', 0)
        
        sentiment_icon = "😊" if sentiment > 0.3 else "😐" if sentiment > -0.3 else "😟"
        
        notification = f"""
📝 **Auto-Replied to Comment**

**From:** {commenter_name}
**Intent:** {intent} {sentiment_icon}
**Original:** "{original_text[:80]}..."
**Reply Sent:** "{reply_text[:120]}..."

✅ Reply has been posted automatically.
"""
        
        # Short spoken version
        spoken = f"Auto-replied to {commenter_name}'s comment about {intent}."
        
        if self.notification_callback:
            self.notification_callback(notification, {
                'type': 'comment_auto_replied',
                'commenter': commenter_name,
                'reply': reply_text,
                'intent': intent,
                'spoken': spoken
            })
        else:
            print(notification)
    
    def _notify_message_replied(self, sender_name: str, original_text: str, reply_text: str, analysis: Dict):
        """Notify user that a message reply was automatically sent"""
        
        intent = analysis.get('intent', 'general')
        
        notification = f"""
💬 **Auto-Replied to Message**

**From:** {sender_name}
**Intent:** {intent}
**Original:** "{original_text[:80]}..."
**Reply Sent:** "{reply_text[:120]}..."

✅ Customer has been responded to automatically.
"""
        
        # Short spoken version
        spoken = f"Auto-replied to {sender_name}'s message about {intent}."
        
        if self.notification_callback:
            self.notification_callback(notification, {
                'type': 'message_auto_replied',
                'sender': sender_name,
                'reply': reply_text,
                'intent': intent,
                'spoken': spoken
            })
        else:
            print(notification)
    
    def _notify_failed_reply(self, name: str, text: str, interaction_type: str):
        """Notify user if auto-reply failed"""
        
        notification = f"""
❌ **Auto-Reply Failed**

**From:** {name}
**Type:** {interaction_type}
**Message:** "{text[:80]}..."

Could not post reply automatically. Please check Facebook API and try again.
"""
        
        if self.notification_callback:
            self.notification_callback(notification, {
                'type': 'reply_failed',
                'name': name,
                'interaction_type': interaction_type
            })
        else:
            print(notification)
    
    def _notify_new_comment_no_reply(self, commenter_name: str, comment_text: str):
        """Notify if no reply was generated (rare)"""
        
        notification = f"""
⚠️ **New Comment (No Auto-Reply Generated)**

**From:** {commenter_name}
**Comment:** "{comment_text[:80]}..."

Could not generate a reply automatically. You may want to respond manually.
"""
        
        if self.notification_callback:
            self.notification_callback(notification, {
                'type': 'comment_no_reply',
                'commenter': commenter_name
            })
        else:
            print(notification)

    def collect_insights_for_existing_posts(self, page_id: str, account_id: str, limit: int = 20) -> Dict:
        """
        Convenience method to fetch and store insights for existing Facebook posts
        """
        print(f"\n📊 Collecting insights for up to {limit} recent posts...")
        result = self.fetch_and_store_all_post_insights(page_id, account_id, limit)

        if result.get('success'):
            print(f"   ✅ Processed {result.get('total_posts', 0)} posts")
            print(f"   ✅ Successfully stored insights for {result.get('success_count', 0)} posts")
            if result.get('fail_count', 0) > 0:
                print(f"   ⚠️ Failed for {result.get('fail_count', 0)} posts (may be too new or no data)")
        else:
            print(f"   ❌ Error: {result.get('error', 'Unknown error')}")

        return result

    def fetch_and_store_all_post_insights(self, page_id: str, account_id: str, limit: int = 20) -> Dict:
        """
        Fetch all posts from Facebook page and directly store insights in business_insights table.
        Now checks for existing insights before fetching.
        """
        connector = self.business_engine.connectors.get(account_id)
        if not connector:
            return {'success': False, 'error': 'No connector'}
        
        access_token = connector.access_tokens.get(page_id)
        if not access_token:
            return {'success': False, 'error': 'No access token'}
        
        # Fetch recent posts from Facebook
        url = f"https://graph.facebook.com/v18.0/{page_id}/posts"
        params = {
            'access_token': access_token,
            'fields': 'id,message,created_time',
            'limit': limit
        }
        
        try:
            response = requests.get(url, params=params, timeout=30)
            if response.status_code != 200:
                return {'success': False, 'error': response.text}
            
            data = response.json()
            posts = data.get('data', [])
            
            # ===== FIRST: Check which posts already have insights =====
            conn = self.db._get_connection()
            existing_posts = set()
            if conn:
                cursor = conn.cursor()
                try:
                    for post in posts:
                        post_id = post.get('id')
                        cursor.execute("SELECT id FROM business_insights WHERE post_id = %s", (post_id,))
                        if cursor.fetchone():
                            existing_posts.add(post_id)
                except Exception as e:
                    self.logger.error(f"Error checking existing posts: {e}")
                finally:
                    cursor.close()
            
            success_count = 0
            skip_count = 0
            fail_count = 0
            
            for post in posts:
                post_id = post.get('id')
                message = post.get('message', '')
                created_time = post.get('created_time')
                
                # ===== SKIP if already have insights =====
                if post_id in existing_posts:
                    self.logger.info(f"⏭️ Skipping post {post_id[:20]}... (already has insights)")
                    skip_count += 1
                    continue
                
                # Parse created_time
                if created_time:
                    try:
                        post_time = datetime.fromisoformat(created_time.replace('Z', '+00:00'))
                    except:
                        post_time = datetime.now()
                else:
                    post_time = datetime.now()
                
                # Fetch insights for this post
                self.logger.info(f"📊 Fetching insights for post: {post_id[:20]}...")
                insights = self.fetch_post_insights(post_id, page_id, account_id)
                
                if insights and any(insights.values()):
                    saved = self._store_insights_directly(
                        platform_post_id=post_id,
                        post_content=message[:500] if message else '',
                        posted_at=post_time,
                        insights=insights
                    )
                    
                    if saved:
                        success_count += 1
                        self.logger.info(f"   ✅ Insights saved - Impressions: {insights.get('post_impressions', 0)}, Likes: {insights.get('post_reactions_like_total', 0)}")
                    else:
                        fail_count += 1
                else:
                    fail_count += 1
                    self.logger.warning(f"   ⚠️ No insights available for post {post_id[:20]}")
            
            return {
                'success': True,
                'total_posts': len(posts),
                'success_count': success_count,
                'skip_count': skip_count,
                'fail_count': fail_count
            }
            
        except Exception as e:
            self.logger.error(f"Error: {e}")
            return {'success': False, 'error': str(e)}

    def _store_insights_directly(self, platform_post_id: str, post_content: str, 
                                posted_at: datetime, insights: Dict) -> bool:
        """
        Store insights directly to business_insights table without business_posts
        Now checks for duplicates before inserting
        """
        conn = self.db._get_connection()
        if not conn:
            return False
        
        cursor = conn.cursor()
        try:
            # ===== CHECK FOR DUPLICATE =====
            cursor.execute("""
                SELECT id FROM business_insights 
                WHERE post_id = %s AND platform = 'facebook'
                ORDER BY captured_at DESC LIMIT 1
            """, (platform_post_id,))
            
            existing = cursor.fetchone()
            
            if existing:
                # Update existing record instead of inserting duplicate
                self.logger.debug(f"Updating existing insights for post {platform_post_id[:20]}")
                
                # Extract metrics (same as before)
                impressions = insights.get('post_impressions', 0)
                unique_impressions = insights.get('post_impressions_unique', 0)
                engaged_users = insights.get('post_engaged_users', 0)
                
                likes = insights.get('post_reactions_like_total', 0)
                loves = insights.get('post_reactions_love_total', 0)
                wows = insights.get('post_reactions_wow_total', 0)
                hahas = insights.get('post_reactions_haha_total', 0)
                sads = insights.get('post_reactions_sad_total', 0)
                angrys = insights.get('post_reactions_angry_total', 0)
                
                total_reactions = likes + loves + wows + hahas + sads + angrys
                clicks = insights.get('post_clicks', 0)
                video_views = insights.get('post_video_views', 0)
                negative_feedback = insights.get('post_negative_feedback', 0)
                positive_feedback = max(0, engaged_users - negative_feedback)
                
                # Update existing record
                cursor.execute("""
                    UPDATE business_insights 
                    SET likes_count = %s, reactions_count = %s, love_count = %s,
                        haha_count = %s, wow_count = %s, sad_count = %s, angry_count = %s,
                        impressions = %s, unique_impressions = %s, clicks = %s,
                        video_views = %s, positive_feedback = %s, negative_feedback = %s,
                        raw_insights = %s, metrics_json = %s, captured_at = NOW()
                    WHERE post_id = %s AND platform = 'facebook'
                """, (
                    likes, total_reactions, loves, hahas, wows, sads, angrys,
                    impressions, unique_impressions, clicks, video_views,
                    positive_feedback, negative_feedback,
                    json.dumps(insights),
                    json.dumps({'collected_at': datetime.now().isoformat()}),
                    platform_post_id
                ))
                
                conn.commit()
                return True
            
            # ===== INSERT NEW RECORD (no duplicate found) =====
            insight_id = str(uuid.uuid4())
            
            # Extract metrics (same as before)
            impressions = insights.get('post_impressions', 0)
            unique_impressions = insights.get('post_impressions_unique', 0)
            engaged_users = insights.get('post_engaged_users', 0)
            
            likes = insights.get('post_reactions_like_total', 0)
            loves = insights.get('post_reactions_love_total', 0)
            wows = insights.get('post_reactions_wow_total', 0)
            hahas = insights.get('post_reactions_haha_total', 0)
            sads = insights.get('post_reactions_sad_total', 0)
            angrys = insights.get('post_reactions_angry_total', 0)
            
            total_reactions = likes + loves + wows + hahas + sads + angrys
            clicks = insights.get('post_clicks', 0)
            video_views = insights.get('post_video_views', 0)
            negative_feedback = insights.get('post_negative_feedback', 0)
            positive_feedback = max(0, engaged_users - negative_feedback)
            
            cursor.execute("""
                INSERT INTO business_insights 
                (id, post_id, platform, post_content, post_type, posted_at,
                likes_count, comments_count, shares_count, reactions_count,
                love_count, haha_count, wow_count, sad_count, angry_count,
                impressions, unique_impressions, clicks, video_views,
                positive_feedback, negative_feedback, neutral_feedback,
                raw_insights, metrics_json, captured_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
            """, (
                insight_id, platform_post_id, 'facebook', post_content, 'page_post', posted_at,
                likes, 0, 0, total_reactions,
                loves, hahas, wows, sads, angrys,
                impressions, unique_impressions, clicks, video_views,
                positive_feedback, negative_feedback, 0,
                json.dumps(insights),
                json.dumps({'collected_at': datetime.now().isoformat()})
            ))
            
            conn.commit()
            return True
            
        except Exception as e:
            self.logger.error(f"Error storing insights: {e}")
            conn.rollback()
            return False
        finally:
            cursor.close()
    

    def fetch_post_insights(self, post_id: str, page_id: str, account_id: str) -> Dict:
        """
        Fetch insights for a specific Facebook post
        
        Args:
            post_id: Facebook post ID (platform_post_id)
            page_id: Facebook page ID
            account_id: Business account ID
        
        Returns:
            Dict with insights data
        """
        connector = self.business_engine.connectors.get(account_id)
        if not connector:
            self.logger.error(f"No connector for account {account_id}")
            return {}
        
        access_token = connector.access_tokens.get(page_id)
        if not access_token:
            self.logger.error(f"No access token for page {page_id}")
            return {}
        
        # Metrics to fetch for a post
        metrics = [
            'post_impressions',
            'post_impressions_unique',
            'post_engaged_users',
            'post_engaged_fan',
            'post_reactions_like_total',
            'post_reactions_love_total',
            'post_reactions_wow_total',
            'post_reactions_haha_total',
            'post_reactions_sad_total',
            'post_reactions_angry_total',
            'post_clicks',
            'post_clicks_unique',
            'post_negative_feedback',
            'post_negative_feedback_unique',
            'post_video_views',
            'post_video_views_unique'
        ]
        
        insights = {}
        
        for metric in metrics:
            url = f"https://graph.facebook.com/v18.0/{post_id}/insights"
            params = {
                'access_token': access_token,
                'metric': metric
            }
            
            try:
                response = requests.get(url, params=params, timeout=30)
                if response.status_code == 200:
                    data = response.json()
                    if data.get('data'):
                        values = data['data'][0].get('values', [])
                        if values:
                            value = values[0].get('value', 0)
                            # Handle different value types
                            if isinstance(value, dict):
                                insights[metric] = value.get('value', 0)
                            else:
                                insights[metric] = value
                else:
                    self.logger.debug(f"Failed to fetch {metric} for post {post_id}: {response.status_code}")
            except Exception as e:
                self.logger.error(f"Error fetching {metric}: {e}")
        
        return insights

    def save_post_insights(self, post_id: str, post_content: str, post_type: str, 
                        posted_at: datetime, insights: Dict) -> bool:
        """
        Save post insights to business_insights table
        
        Args:
            post_id: Business post ID (from business_posts table)
            post_content: Content of the post
            post_type: Type of post (engagement, educational, etc.)
            posted_at: When the post was published
            insights: Dictionary of insights from Facebook API
        
        Returns:
            True if saved successfully, False otherwise
        """
        conn = self.db._get_connection()
        if not conn:
            self.logger.error("Database connection failed")
            return False
        
        cursor = conn.cursor()
        try:
            insight_id = str(uuid.uuid4())
            
            # Extract metrics
            impressions = insights.get('post_impressions', 0)
            unique_impressions = insights.get('post_impressions_unique', 0)
            engaged_users = insights.get('post_engaged_users', 0)
            
            # Reactions
            likes = insights.get('post_reactions_like_total', 0)
            loves = insights.get('post_reactions_love_total', 0)
            wows = insights.get('post_reactions_wow_total', 0)
            hahas = insights.get('post_reactions_haha_total', 0)
            sads = insights.get('post_reactions_sad_total', 0)
            angrys = insights.get('post_reactions_angry_total', 0)
            
            total_reactions = likes + loves + wows + hahas + sads + angrys
            
            # Clicks
            clicks = insights.get('post_clicks', 0)
            unique_clicks = insights.get('post_clicks_unique', 0)
            
            # Video views
            video_views = insights.get('post_video_views', 0)
            unique_video_views = insights.get('post_video_views_unique', 0)
            
            # Feedback
            negative_feedback = insights.get('post_negative_feedback', 0)
            unique_negative_feedback = insights.get('post_negative_feedback_unique', 0)
            
            # Calculate positive feedback (engaged users minus negative)
            positive_feedback = max(0, engaged_users - negative_feedback)
            
            # Store raw insights as JSON
            raw_insights_json = json.dumps(insights)
            
            # Build metrics JSON
            metrics_json = {
                'unique_impressions': unique_impressions,
                'unique_clicks': unique_clicks,
                'unique_video_views': unique_video_views,
                'unique_negative_feedback': unique_negative_feedback,
                'collected_at': datetime.now().isoformat()
            }
            
            cursor.execute("""
                INSERT INTO business_insights 
                (id, post_id, platform, post_content, post_type, posted_at,
                likes_count, comments_count, shares_count, reactions_count,
                love_count, haha_count, wow_count, sad_count, angry_count,
                impressions, unique_impressions, clicks, video_views,
                positive_feedback, negative_feedback, neutral_feedback,
                raw_insights, metrics_json, captured_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
            """, (
                insight_id,
                post_id,
                'facebook',
                post_content[:500] if post_content else '',
                post_type,
                posted_at,
                likes,                    # likes_count
                0,                        # comments_count (not available in post insights)
                0,                        # shares_count (not available in post insights)
                total_reactions,          # reactions_count
                loves,                    # love_count
                hahas,                    # haha_count
                wows,                     # wow_count
                sads,                     # sad_count
                angrys,                   # angry_count
                impressions,              # impressions
                unique_impressions,       # unique_impressions
                clicks,                   # clicks
                video_views,              # video_views
                positive_feedback,        # positive_feedback
                negative_feedback,        # negative_feedback
                0,                        # neutral_feedback
                raw_insights_json,        # raw_insights
                json.dumps(metrics_json)  # metrics_json
            ))
            
            conn.commit()
            self.logger.info(f"📊 Insights saved for post {post_id}")
            return True
            
        except Exception as e:
            self.logger.error(f"Error saving insights: {e}")
            conn.rollback()
            return False
        finally:
            cursor.close()

    def fetch_page_insights(self, page_id: str, account_id: str) -> Dict:
        """
        Fetch page-level insights (for the page, not specific posts)
        
        Args:
            page_id: Facebook page ID
            account_id: Business account ID
        
        Returns:
            Dict with page insights data
        """
        connector = self.business_engine.connectors.get(account_id)
        if not connector:
            return {}
        
        access_token = connector.access_tokens.get(page_id)
        if not access_token:
            return {}
        
        # Page-level metrics
        metrics = [
            'page_impressions',
            'page_impressions_unique',
            'page_engaged_users',
            'page_fans',
            'page_fan_adds',
            'page_fan_removes',
            'page_views_total',
            'page_views_total_unique',
            'page_actions_post_reactions_like_total',
            'page_actions_post_reactions_love_total',
            'page_actions_post_reactions_wow_total',
            'page_actions_post_reactions_haha_total',
            'page_actions_post_reactions_sad_total',
            'page_actions_post_reactions_angry_total',
            'page_positive_feedback_by_type',
            'page_negative_feedback_by_type'
        ]
        
        today = date.today().isoformat()
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        
        insights = {}
        
        for metric in metrics:
            url = f"https://graph.facebook.com/v18.0/{page_id}/insights"
            params = {
                'access_token': access_token,
                'metric': metric,
                'since': yesterday,
                'until': today
            }
            
            try:
                response = requests.get(url, params=params, timeout=30)
                if response.status_code == 200:
                    data = response.json()
                    if data.get('data'):
                        values = data['data'][0].get('values', [])
                        if values:
                            value = values[0].get('value', 0)
                            if isinstance(value, dict):
                                insights[metric] = value.get('value', 0)
                            else:
                                insights[metric] = value
            except Exception as e:
                self.logger.error(f"Error fetching {metric}: {e}")
        
        return insights

    def save_page_insights(self, page_id: str, insights: Dict) -> bool:
        """
        Save page-level insights to business_insights table with post_id = page_id
        
        Args:
            page_id: Facebook page ID (will be stored as post_id)
            insights: Dictionary of page insights
        
        Returns:
            True if saved successfully
        """
        conn = self.db._get_connection()
        if not conn:
            return False
        
        cursor = conn.cursor()
        try:
            insight_id = str(uuid.uuid4())
            
            # Extract metrics
            impressions = insights.get('page_impressions', 0)
            unique_impressions = insights.get('page_impressions_unique', 0)
            engaged_users = insights.get('page_engaged_users', 0)
            page_views = insights.get('page_views_total', 0)
            
            # Reactions
            likes = insights.get('page_actions_post_reactions_like_total', 0)
            loves = insights.get('page_actions_post_reactions_love_total', 0)
            wows = insights.get('page_actions_post_reactions_wow_total', 0)
            hahas = insights.get('page_actions_post_reactions_haha_total', 0)
            sads = insights.get('page_actions_post_reactions_sad_total', 0)
            angrys = insights.get('page_actions_post_reactions_angry_total', 0)
            
            total_reactions = likes + loves + wows + hahas + sads + angrys
            
            # Feedback
            positive_feedback = insights.get('page_positive_feedback_by_type', 0)
            negative_feedback = insights.get('page_negative_feedback_by_type', 0)
            
            # Fan metrics
            fan_adds = insights.get('page_fan_adds', 0)
            fan_removes = insights.get('page_fan_removes', 0)
            net_fan_change = fan_adds - fan_removes
            
            raw_insights_json = json.dumps(insights)
            
            cursor.execute("""
                INSERT INTO business_insights 
                (id, post_id, platform, post_content, post_type, posted_at,
                likes_count, reactions_count, love_count, haha_count, wow_count, 
                sad_count, angry_count, impressions, unique_impressions,
                positive_feedback, negative_feedback, raw_insights, metrics_json, captured_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
            """, (
                insight_id,
                page_id,
                'facebook',
                'Page Insights',
                'page_analytics',
                datetime.now(),
                likes,                    # likes_count
                total_reactions,          # reactions_count
                loves,                    # love_count
                hahas,                    # haha_count
                wows,                     # wow_count
                sads,                     # sad_count
                angrys,                   # angry_count
                impressions,              # impressions
                unique_impressions,       # unique_impressions
                positive_feedback,        # positive_feedback
                negative_feedback,        # negative_feedback
                raw_insights_json,        # raw_insights
                json.dumps({
                    'page_views': page_views,
                    'engaged_users': engaged_users,
                    'fan_adds': fan_adds,
                    'fan_removes': fan_removes,
                    'net_fan_change': net_fan_change,
                    'collected_at': datetime.now().isoformat()
                })
            ))
            
            conn.commit()
            self.logger.info(f"📊 Page insights saved for {page_id}")
            return True
            
        except Exception as e:
            self.logger.error(f"Error saving page insights: {e}")
            conn.rollback()
            return False
        finally:
            cursor.close()
    

    # ============================================================================
    # DATABASE OPERATIONS
    # ============================================================================
    
    def _save_comment_to_db(self, comment: Dict, analysis: Dict, 
                       reply: str, account: Dict, post_id: str, 
                       auto_replied: bool = True):
        """Save comment to database with auto-reply flag"""
        conn = self.db._get_connection()
        if not conn:
            return
        
        cursor = conn.cursor()
        try:
            comment_id = comment.get('id')
            
            # Check if already exists
            cursor.execute("SELECT id FROM business_comments WHERE id = %s", (comment_id,))
            exists = cursor.fetchone()
            
            # Clear unread results
            while cursor.nextset():
                pass
            
            if exists:
                # Update existing record
                cursor.execute("""
                    UPDATE business_comments 
                    SET response_generated = %s, auto_replied = %s, replied_at = NOW(),
                        sentiment_score = %s, intent_type = %s
                    WHERE id = %s
                """, (reply, auto_replied, analysis.get('sentiment', 0), 
                    analysis.get('intent', 'general'), comment_id))
            else:
                # Insert new record
                cursor.execute("""
                    INSERT INTO business_comments 
                    (id, post_id, commenter_name, commenter_id, comment_text, 
                    sentiment_score, intent_type, response_generated, 
                    needs_response, auto_replied, replied_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                """, (
                    comment_id,
                    post_id,
                    comment.get('from_name'),
                    comment.get('from_id'),
                    comment.get('text'),
                    analysis.get('sentiment', 0),
                    analysis.get('intent', 'general'),
                    reply,
                    False,
                    auto_replied
                ))
            
            conn.commit()
            logger.info(f"💾 Comment saved: {comment_id[:20]}...")
            
        except Exception as e:
            logger.error(f"Error saving comment to DB: {e}")
        finally:
            cursor.close()
            
    def _save_message_to_db(self, message: Dict, account: Dict, 
                       replied: bool = True, reply_text: str = None):
        """Save EACH message individually (not by conversation)"""
        conn = self.db._get_connection()
        if not conn:
            return
        
        cursor = conn.cursor()
        try:
            message_id = message.get('id')
            conversation_id = message.get('conversation_id')
            message_text = message.get('text', '')
            
            # Check if this exact message already exists
            cursor.execute("SELECT id FROM business_messages WHERE id = %s", (message_id,))
            exists = cursor.fetchone()
            
            while cursor.nextset():
                pass
            
            if exists:
                # Update existing message record
                cursor.execute("""
                    UPDATE business_messages 
                    SET replied = %s, reply_text = %s, auto_replied = %s, replied_at = NOW()
                    WHERE id = %s
                """, (replied, reply_text, True, message_id))
            else:
                # Insert new message record
                cursor.execute("""
                    INSERT INTO business_messages 
                    (id, conversation_id, sender_name, sender_id, message_text, 
                    replied, reply_text, auto_replied, replied_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
                """, (
                    message_id,
                    conversation_id,
                    message.get('from_name'),
                    message.get('from_id'),
                    message_text,
                    replied,
                    reply_text,
                    True
                ))
            
            conn.commit()
            logger.info(f"💾 Message {message_id[:20]} saved (replied={replied})")
            
        except Exception as e:
            logger.error(f"Error saving to DB: {e}")
        finally:
            cursor.close()

    def _ensure_tables_exist(self):
        """Ensure all required database tables exist with image support"""
        conn = self.db._get_connection()
        if not conn:
            logger.error("Cannot connect to database to create tables")
            return
        
        cursor = conn.cursor()
        try:
            # ===== BUSINESS COMMENTS TABLE =====
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS business_comments (
                    id VARCHAR(100) PRIMARY KEY,
                    post_id VARCHAR(100),
                    commenter_name VARCHAR(255),
                    commenter_id VARCHAR(255),
                    comment_text TEXT,
                    sentiment_score DECIMAL(3,2),
                    intent_type VARCHAR(50),
                    response_generated TEXT,
                    needs_response BOOLEAN DEFAULT FALSE,
                    auto_replied BOOLEAN DEFAULT FALSE,
                    replied_at TIMESTAMP NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()
            
            while cursor.nextset():
                pass
            
            # ===== BUSINESS MESSAGES TABLE WITH IMAGE SUPPORT =====
            cursor.execute("SHOW TABLES LIKE 'business_messages'")
            table_exists = cursor.fetchone()
            
            while cursor.nextset():
                pass
            
            if not table_exists:
                cursor.execute("""
                    CREATE TABLE business_messages (
                        id VARCHAR(100) PRIMARY KEY,
                        conversation_id VARCHAR(100),
                        sender_name VARCHAR(255),
                        sender_id VARCHAR(255),
                        message_text TEXT,
                        replied BOOLEAN DEFAULT FALSE,
                        reply_text TEXT,
                        auto_replied BOOLEAN DEFAULT FALSE,
                        has_images BOOLEAN DEFAULT FALSE,
                        image_urls TEXT,
                        image_data LONGBLOB,
                        product_matches TEXT,
                        embedding TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        replied_at TIMESTAMP NULL,
                        INDEX idx_conversation (conversation_id),
                        INDEX idx_message (id),
                        INDEX idx_replied (replied),
                        INDEX idx_has_images (has_images)
                    )
                """)
                conn.commit()
                logger.info("✅ Created business_messages table with image support")
            else:
                cursor.execute("DESCRIBE business_messages")
                columns = [col[0] for col in cursor.fetchall()]
                
                while cursor.nextset():
                    pass
                
                if 'has_images' not in columns:
                    cursor.execute("ALTER TABLE business_messages ADD COLUMN has_images BOOLEAN DEFAULT FALSE")
                    conn.commit()
                    logger.info("✅ Added has_images column")
                
                if 'image_urls' not in columns:
                    cursor.execute("ALTER TABLE business_messages ADD COLUMN image_urls TEXT")
                    conn.commit()
                    logger.info("✅ Added image_urls column")
                
                if 'image_data' not in columns:
                    cursor.execute("ALTER TABLE business_messages ADD COLUMN image_data LONGBLOB")
                    conn.commit()
                    logger.info("✅ Added image_data column")
                
                if 'product_matches' not in columns:
                    cursor.execute("ALTER TABLE business_messages ADD COLUMN product_matches TEXT")
                    conn.commit()
                    logger.info("✅ Added product_matches column")
                
                # ===== ADD EMBEDDING COLUMN =====
                if 'embedding' not in columns:
                    cursor.execute("ALTER TABLE business_messages ADD COLUMN embedding TEXT")
                    conn.commit()
                    logger.info("✅ Added embedding column to business_messages")
                
                logger.info("✅ business_messages table verified with embedding support")
            
            
            # ===== NEW: BUSINESS INSIGHTS TABLE =====
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS business_insights (
                    id VARCHAR(100) PRIMARY KEY,
                    post_id VARCHAR(100),
                    platform VARCHAR(50) DEFAULT 'facebook',
                    post_content TEXT,
                    post_type VARCHAR(50),
                    posted_at TIMESTAMP,
                    
                    -- Engagement metrics
                    likes_count INT DEFAULT 0,
                    comments_count INT DEFAULT 0,
                    shares_count INT DEFAULT 0,
                    reactions_count INT DEFAULT 0,
                    love_count INT DEFAULT 0,
                    haha_count INT DEFAULT 0,
                    wow_count INT DEFAULT 0,
                    sad_count INT DEFAULT 0,
                    angry_count INT DEFAULT 0,
                    
                    -- Reach metrics
                    reach INT DEFAULT 0,
                    impressions INT DEFAULT 0,
                    unique_impressions INT DEFAULT 0,
                    
                    -- Click metrics
                    clicks INT DEFAULT 0,
                    link_clicks INT DEFAULT 0,
                    photo_clicks INT DEFAULT 0,
                    video_views INT DEFAULT 0,
                    
                    -- Conversion metrics
                    leads_generated INT DEFAULT 0,
                    orders_placed INT DEFAULT 0,
                    revenue DECIMAL(12,2) DEFAULT 0,
                    
                    -- Time metrics
                    avg_watch_time DECIMAL(10,2),
                    total_watch_time INT DEFAULT 0,
                    
                    -- Customer feedback
                    positive_feedback INT DEFAULT 0,
                    negative_feedback INT DEFAULT 0,
                    neutral_feedback INT DEFAULT 0,
                    
                    -- Store as JSON for flexible data
                    raw_insights JSON,
                    metrics_json JSON,
                    
                    -- Metadata
                    captured_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    
                    INDEX idx_post_id (post_id),
                    INDEX idx_platform (platform),
                    INDEX idx_posted_at (posted_at),
                    INDEX idx_captured (captured_at)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            conn.commit()
            logger.info("✅ Created business_insights table")
            
            # ===== Also add indexes for better query performance =====
            try:
                cursor.execute("CREATE INDEX idx_insights_post_type ON business_insights(post_type)")
            except:
                pass

            try:
                cursor.execute("CREATE INDEX idx_insights_engagement ON business_insights(likes_count, comments_count, shares_count)")
            except:
                pass
            
            while cursor.nextset():
                pass
            
            conn.commit()
            logger.info("✅ All business tables ready with image support")

            # ===== NEW: CUSTOMER ORDERS TABLE =====
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS customer_orders (
                    id VARCHAR(100) PRIMARY KEY,
                    order_number VARCHAR(50) UNIQUE,
                    customer_name VARCHAR(255),
                    customer_id VARCHAR(255),
                    customer_phone VARCHAR(50),
                    customer_address TEXT,
                    product_name VARCHAR(255),
                    product_id VARCHAR(100),
                    product_price DECIMAL(12,2),
                    quantity INT DEFAULT 1,
                    total_amount DECIMAL(12,2),
                    order_status VARCHAR(50) DEFAULT 'pending',
                    payment_method VARCHAR(50),
                    conversation_id VARCHAR(100),
                    order_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    processed_at TIMESTAMP NULL,
                    notes TEXT,
                    INDEX idx_customer (customer_id),
                    INDEX idx_status (order_status),
                    INDEX idx_order_date (order_date),
                    INDEX idx_conversation (conversation_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            conn.commit()
            logger.info("✅ Created customer_orders table")

            # ===== CONVERSATION STATE TABLE (for tracking order collection) =====
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS conversation_states (
                    id VARCHAR(100) PRIMARY KEY,
                    conversation_id VARCHAR(100) UNIQUE,
                    customer_id VARCHAR(255),
                    customer_name VARCHAR(255),
                    state VARCHAR(50) DEFAULT 'idle',
                    collected_data JSON,
                    product_info JSON,
                    last_message_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    INDEX idx_conversation (conversation_id),
                    INDEX idx_state (state),
                    INDEX idx_customer (customer_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            conn.commit()
            logger.info("✅ Created conversation_states table")
            
        except Exception as e:
            logger.error(f"Error creating/verifying tables: {e}")
        finally:
            cursor.close()
        
    # ============================================================================
    # PUBLIC QUERY METHODS
    # ============================================================================
    
    def get_pending_comments(self, limit: int = 10) -> List[Dict]:
        """Get comments that need response (should be empty with auto-reply)"""
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT * FROM business_comments 
                WHERE needs_response = TRUE 
                ORDER BY created_at ASC 
                LIMIT %s
            """, (limit,))
            return cursor.fetchall()
        except Exception as e:
            logger.error(f"Error getting pending comments: {e}")
            return []
        finally:
            cursor.close()
    
    def get_pending_messages(self, limit: int = 10) -> List[Dict]:
        """Get messages that need reply (should be empty with auto-reply)"""
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT * FROM business_messages 
                WHERE replied = FALSE 
                ORDER BY created_at ASC 
                LIMIT %s
            """, (limit,))
            return cursor.fetchall()
        except Exception as e:
            logger.error(f"Error getting pending messages: {e}")
            return []
        finally:
            cursor.close()
    
    def get_recent_activity(self, limit: int = 20) -> List[Dict]:
        """Get recent auto-reply activity"""
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            # Get recent comments with auto-reply
            cursor.execute("""
                SELECT 'comment' as type, commenter_name as name, comment_text as text, 
                       response_generated as reply, replied_at as replied_at
                FROM business_comments 
                WHERE auto_replied = TRUE 
                ORDER BY replied_at DESC 
                LIMIT %s
            """, (limit,))
            comments = cursor.fetchall()
            
            # Get recent messages with auto-reply
            cursor.execute("""
                SELECT 'message' as type, sender_name as name, message_text as text,
                       reply_text as reply, replied_at as replied_at
                FROM business_messages 
                WHERE auto_replied = TRUE 
                ORDER BY replied_at DESC 
                LIMIT %s
            """, (limit,))
            messages = cursor.fetchall()
            
            # Combine and sort
            all_activity = comments + messages
            all_activity.sort(key=lambda x: x.get('replied_at', ''), reverse=True)
            
            return all_activity[:limit]
        except Exception as e:
            logger.error(f"Error getting recent activity: {e}")
            return []
        finally:
            cursor.close()

    # ============================================================================
    # GROWTH MODULES (NEW)
    # ============================================================================
    
    def init_growth_modules(self, groq_client, business_engine):
        """Initialize growth modules after FacebookPageMonitor is created"""
        self.poster = FacebookPoster(business_engine, self.db, groq_client)
        self.content_gen = ContentGenerator(groq_client)
        self.campaign_manager = GrowthCampaignManager(self.db, self.poster, self.content_gen)
        self.lead_detector = LeadDetector(self.db, groq_client)
        self.logger.info("✅ Growth modules initialized")
    
    def start_7day_campaign(self, page_id: str, account_id: str) -> str:
        """Start 7-day growth campaign to 10K views"""
        if not hasattr(self, 'campaign_manager') or not self.campaign_manager:
            self.logger.error("Campaign manager not initialized")
            return None
        
        campaign_id = self.campaign_manager.start_campaign(f"7-Day Growth - {date.today()}")
        
        if campaign_id:
            # Schedule first day's posts
            posts = self.content_gen.generate_engagement_post(post_type="question")
            self.poster.schedule_post(page_id, account_id, posts, 
                                    datetime.now() + timedelta(hours=1), "engagement")
            
            self.logger.info(f"🚀 7-Day campaign started! Target: 10,000 views")
            
            # Send notification
            if self.notification_callback:
                self.notification_callback(
                    f"🚀 7-DAY GROWTH CAMPAIGN STARTED!\n\nTarget: 10,000 views in 7 days\nDaily target: 1,429 views\n\nI'll post daily and track progress!",
                    {'type': 'campaign_started', 'campaign_id': campaign_id}
                )
        
        return campaign_id
    
    def get_campaign_report(self, campaign_id: str) -> str:
        """Get human-readable campaign status report"""
        if not hasattr(self, 'campaign_manager') or not self.campaign_manager:
            return "Campaign manager not initialized"
        
        status = self.campaign_manager.get_campaign_status(campaign_id)
        if not status:
            return "Campaign not found"
        
        report = f"""
╔══════════════════════════════════════════════════════════╗
║           7-DAY GROWTH CAMPAIGN REPORT                   ║
╠══════════════════════════════════════════════════════════╣
║ Campaign: {status['campaign']['campaign_name']}
║ Progress: {status['progress_percent']}% ({status['campaign']['actual_total_views']}/{status['campaign']['target_total_views']} views)
║ Status: {'✅ ON TRACK' if status['on_track'] else '⚠️ BEHIND TARGET'}
║ Days remaining: {status['days_remaining']}
║ Views needed today: {status['views_needed_today']}
╠══════════════════════════════════════════════════════════╣
║ DAILY BREAKDOWN:
"""
        
        for day in status['daily_targets']:
            progress = "✅" if day['actual_views'] >= day['target_views'] else "⚠️"
            report += f"\n║ Day {day['day_number']}: {progress} {day['actual_views']}/{day['target_views']} views"
        
        report += f"""
╚══════════════════════════════════════════════════════════╝
"""
        return report


# ============================================================================
# UPDATED INTEGRATION FUNCTION
# ============================================================================

def integrate_facebook_monitor_with_growth(brain_hub, business_engine, cognitive_modules, db_manager, groq_client):
    """Integrate Facebook Monitor WITH growth modules and vision engine"""
    try:
        monitor = FacebookPageMonitor(business_engine, cognitive_modules, db_manager)
        
        # Attach vision engine if available
        if hasattr(brain_hub, 'lightweight_vision'):
            monitor.set_vision_engine(brain_hub.lightweight_vision)
            logger.info("✅ Vision engine attached to Facebook monitor")
        
        monitor.init_growth_modules(groq_client, business_engine)
        
        if hasattr(brain_hub, 'chat_manager'):
            monitor.set_notification_callback(brain_hub.chat_manager.show_notification)
        
        monitor.start(check_interval_seconds=60)
        
        # Scheduled post checker
        def check_scheduled_posts():
            while True:
                time.sleep(300)
                if hasattr(monitor, 'poster') and monitor.poster:
                    monitor.poster.publish_scheduled_posts()
        
        scheduler_thread = threading.Thread(target=check_scheduled_posts, daemon=True)
        scheduler_thread.start()
        
        brain_hub.facebook_monitor = monitor
        
        # Add product check method to brain_hub
        brain_hub.check_product_from_image = lambda path: monitor.check_product_from_image_direct(path)
        
        logger.info("✅ Facebook Monitor WITH Product Detection integrated")
        return monitor
        
    except Exception as e:
        logger.error(f"❌ Failed to integrate: {e}")
        return None


# # ============================================================================
# # INTEGRATION FUNCTION
# # ============================================================================

# def integrate_facebook_monitor(brain_hub, business_engine, cognitive_modules, db_manager):
#     """Integrate Facebook monitor with Brain Hub"""
#     try:
#         monitor = FacebookPageMonitor(business_engine, cognitive_modules, db_manager)
        
#         # Set callback for notifications
#         if hasattr(brain_hub, 'chat_manager'):
#             monitor.set_notification_callback(brain_hub.chat_manager.show_notification)
        
#         # Start monitoring (checks every 60 seconds)
#         monitor.start(check_interval_seconds=60)
        
#         # Attach to brain hub
#         brain_hub.facebook_monitor = monitor
        
#         # Add convenience methods
#         def get_pending_comments(self):
#             return self.facebook_monitor.get_pending_comments()
        
#         def get_pending_messages(self):
#             return self.facebook_monitor.get_pending_messages()
        
#         def get_recent_activity(self):
#             return self.facebook_monitor.get_recent_activity()
        
#         brain_hub.get_pending_comments = get_pending_comments.__get__(brain_hub)
#         brain_hub.get_pending_messages = get_pending_messages.__get__(brain_hub)
#         brain_hub.get_recent_activity = get_recent_activity.__get__(brain_hub)
        
#         logger.info("✅ Facebook Monitor integrated with Brain Hub")
#         return monitor
        
#     except Exception as e:
#         logger.error(f"❌ Failed to integrate Facebook Monitor: {e}")
#         return None
    

    