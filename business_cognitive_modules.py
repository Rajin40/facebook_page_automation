"""
===============================================================================
BUSINESS COGNITIVE MODULES v1.0
===============================================================================
Adds cognitive intelligence to Business Intelligence Engine:
- Comment intent classification
- Human-like reply generation  
- Product catalog management
- Customer memory and profiling
- Growth opportunity detection

Uses the same Groq client pattern as your existing chatbots
===============================================================================
"""

import sys
sys.path.append("D:/python/jervis")

import json
import re
import uuid
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict
from enum import Enum

import mysql.connector
from mysql.connector import Error


# ============================================================================
# ENUMS FOR COGNITIVE MODULES
# ============================================================================

class CommentIntent(Enum):
    QUESTION = "question"
    COMPLAINT = "complaint"
    PRAISE = "praise"
    FEEDBACK = "feedback"
    SPAM = "spam"
    GENERAL = "general"


class CustomerValue(Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NEW = "new"


# ============================================================================
# DATABASE MANAGER FOR COGNITIVE TABLES
# ============================================================================

class CognitiveDatabaseManager:
    """Manages cognitive module database tables"""
    
    def __init__(self, db_config: Dict):
        self.db_config = db_config
        self.connection = None
        self.logger = logging.getLogger(f"{__name__}.CognitiveDB")
    
    def _get_connection(self):
        """Get database connection"""
        try:
            if not self.connection or not self.connection.is_connected():
                # Start with a clean copy of config
                config = self.db_config.copy()
                
                # Remove autocommit if present to avoid duplication
                if 'autocommit' in config:
                    del config['autocommit']
                
                # Add connection parameters
                config['autocommit'] = True
                config['connection_timeout'] = 30
                
                self.connection = mysql.connector.connect(**config)
            return self.connection
        except Error as e:
            self.logger.error(f"Database connection error: {e}")
            return None
    
    def init_cognitive_tables(self):
        """Initialize cognitive module tables"""
        conn = self._get_connection()
        if not conn:
            return False
        
        cursor = conn.cursor()
        try:
            # Products table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    id VARCHAR(36) PRIMARY KEY,
                    name VARCHAR(255) NOT NULL,
                    description TEXT,
                    price DECIMAL(10,2),
                    category VARCHAR(100),
                    image_urls JSON,
                    stock_quantity INT DEFAULT 0,
                    is_active BOOLEAN DEFAULT TRUE,
                    keywords JSON,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    INDEX idx_category (category),
                    INDEX idx_active (is_active)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            
            # Customer profiles table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS customer_profiles (
                    id VARCHAR(36) PRIMARY KEY,
                    platform_user_id VARCHAR(255) UNIQUE,
                    name VARCHAR(255),
                    email VARCHAR(255),
                    total_interactions INT DEFAULT 0,
                    avg_sentiment DECIMAL(3,2) DEFAULT 0,
                    customer_value VARCHAR(20) DEFAULT 'new',
                    interests JSON,
                    first_interaction TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_interaction TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_platform_user (platform_user_id),
                    INDEX idx_customer_value (customer_value)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            
            # Customer interactions table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS customer_interactions (
                    id VARCHAR(36) PRIMARY KEY,
                    customer_id VARCHAR(36),
                    interaction_type VARCHAR(50),
                    content TEXT,
                    sentiment DECIMAL(3,2),
                    resolved BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (customer_id) REFERENCES customer_profiles(id) ON DELETE CASCADE,
                    INDEX idx_customer (customer_id),
                    INDEX idx_created (created_at)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            
            # Comments analysis cache table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS comment_analysis_cache (
                    id VARCHAR(36) PRIMARY KEY,
                    comment_text TEXT,
                    intent VARCHAR(50),
                    sentiment DECIMAL(3,2),
                    urgency VARCHAR(20),
                    topic VARCHAR(50),
                    needs_response BOOLEAN,
                    confidence DECIMAL(3,2),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_comment_hash (comment_text(255))
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            
            conn.commit()
            self.logger.info("✅ Cognitive tables ready")
            return True
            
        except Error as e:
            self.logger.error(f"Error creating cognitive tables: {e}")
            return False
        finally:
            cursor.close()
    
    def save_comment_analysis(self, comment_text: str, analysis: Dict) -> bool:
        """Cache comment analysis result"""
        conn = self._get_connection()
        if not conn:
            return False
        
        cursor = conn.cursor()
        try:
            analysis_id = str(uuid.uuid4())
            cursor.execute("""
                INSERT INTO comment_analysis_cache 
                (id, comment_text, intent, sentiment, urgency, topic, needs_response, confidence)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                analysis_id, comment_text[:500],
                analysis.get('intent', 'general'),
                analysis.get('sentiment', 0),
                analysis.get('urgency', 'medium'),
                analysis.get('topic', 'general'),
                analysis.get('needs_response', True),
                analysis.get('confidence', 0.7)
            ))
            conn.commit()
            return True
        except Error as e:
            self.logger.error(f"Error saving comment analysis: {e}")
            return False
        finally:
            cursor.close()



# ============================================================================
# INTENT CLASSIFIER
# ============================================================================

class IntentClassifier:
    """Classifies customer intent from comments"""
    
    def __init__(self, groq_client, db: CognitiveDatabaseManager = None):
        self.groq = groq_client  # ← Will work with any client that has get_completion()
        self.db = db
    
    def classify(self, comment_text: str, use_cache: bool = True) -> Dict:
        """Returns intent, sentiment, urgency, topic"""
        
        # Check cache first
        if use_cache and self.db:
            cached = self._check_cache(comment_text)
            if cached:
                return cached
        
        prompt = f"""
        Analyze this customer comment and return ONLY JSON:
        
        Comment: "{comment_text}"
        
        Return: 
        {{
            "intent": "question|complaint|praise|feedback|spam|general",
            "sentiment": (number from -1 to 1),
            "urgency": "high|medium|low",
            "topic": "product|pricing|support|shipping|content|general",
            "needs_response": true/false,
            "confidence": (number from 0 to 1)
        }}
        """
        
        try:
            messages = [
                {"role": "system", "content": "You are a comment analyzer for a business page. Return ONLY valid JSON."},
                {"role": "user", "content": prompt}
            ]
            
            result = self.groq.get_completion(messages, max_tokens=200, temperature=0.3)
            json_match = re.search(r'\{.*\}', result, re.DOTALL)
            
            if json_match:
                analysis = json.loads(json_match.group())
                # Cache the result
                if self.db:
                    self.db.save_comment_analysis(comment_text, analysis)
                return analysis
            
            return self._default_analysis()
                    
        except Exception as e:
            print(f"[IntentClassifier] Error: {e}")
            return self._default_analysis()
    
    def _check_cache(self, comment_text: str) -> Optional[Dict]:
        """Check if comment was analyzed before"""
        if not self.db:
            return None
        
        conn = self.db._get_connection()
        if not conn:
            return None
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT intent, sentiment, urgency, topic, needs_response, confidence
                FROM comment_analysis_cache
                WHERE comment_text = %s
                ORDER BY created_at DESC
                LIMIT 1
            """, (comment_text[:500],))
            row = cursor.fetchone()
            if row:
                return {
                    'intent': row['intent'],
                    'sentiment': row['sentiment'],
                    'urgency': row['urgency'],
                    'topic': row['topic'],
                    'needs_response': row['needs_response'],
                    'confidence': row['confidence']
                }
            return None
        except Exception as e:
            print(f"[IntentClassifier] Cache error: {e}")
            return None
        finally:
            cursor.close()
    
    def _default_analysis(self) -> Dict:
        return {
            'intent': 'general',
            'sentiment': 0,
            'urgency': 'medium',
            'topic': 'general',
            'needs_response': True,
            'confidence': 0.5
        }


# ============================================================================
# HUMAN-LIKE REPLY GENERATOR
# ============================================================================

class HumanLikeReplyGenerator:
    """Generates natural, human-like replies to comments"""
    
    def __init__(self, groq_client):
        self.groq = groq_client
    
    def generate(self, comment_text: str, customer_name: str = None, 
                 product_info: Dict = None, customer_history: List = None,
                 brand_voice: str = "professional but friendly") -> str:
        """Generate a reply that sounds human, not robotic"""
        
        history_text = ""
        if customer_history:
            recent = customer_history[:2]
            history_text = "\nPrevious interactions with this customer:\n"
            for h in recent:
                history_text += f"- {h.get('interaction_type', 'comment')}: {h.get('content', '')[:80]}\n"
        
        product_text = ""
        if product_info:
            product_text = f"""
            PRODUCT REFERENCED:
            - Name: {product_info.get('name', '')}
            - Price: ${product_info.get('price', 0):.2f}
            - Description: {product_info.get('description', '')[:150]}
            """
        
        prompt = f"""
        Generate a natural, human-like reply to this customer comment for Mind Fuel page.
        
        COMMENT: "{comment_text}"
        CUSTOMER: {customer_name or 'Valued customer'}
        {history_text}
        {product_text}
        BRAND VOICE: {brand_voice}
        
        REPLY RULES:
        - Sound like a real person, not a robot or AI
        - Be warm, conversational, and helpful
        - Answer questions directly and completely
        - Show appreciation for positive comments
        - Apologize and offer solutions for complaints
        - Keep under 120 words
        - End with an engaging question when appropriate
        - Use emojis sparingly (1-2 max)
        
        Write the reply:
        """
        
        try:
            messages = [
                {"role": "system", "content": "You are a helpful business assistant for Mind Fuel. Write natural, human-like replies."},
                {"role": "user", "content": prompt}
            ]
            
            reply = self.groq.get_completion(messages, max_tokens=300, temperature=0.8)
            return reply.strip()
            
        except Exception as e:
            print(f"[ReplyGenerator] Error: {e}")
            return self._fallback_reply(customer_name)
    
    def _fallback_reply(self, customer_name: str = None) -> str:
        name = customer_name or "there"
        return f"Thanks for your comment, {name}! We really appreciate you reaching out. Is there anything specific you'd like to know about our content or products? 😊"


# ============================================================================
# PRODUCT MANAGER
# ============================================================================

class ProductManager:
    """Manages product catalog and intelligence"""
    
    def __init__(self, db: CognitiveDatabaseManager):
        self.db = db
    
    def add_product(self, name: str, description: str, price: float, 
                    category: str = "general", image_urls: List[str] = None,
                    stock: int = 0, keywords: List[str] = None) -> str:
        """Add a new product to catalog"""
        product_id = str(uuid.uuid4())
        
        conn = self.db._get_connection()
        if not conn:
            return None
        
        cursor = conn.cursor()
        try:
            cursor.execute("""
                INSERT INTO products (id, name, description, price, category, image_urls, stock_quantity, keywords)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (product_id, name, description, price, category, 
                  json.dumps(image_urls or []), stock, json.dumps(keywords or [])))
            conn.commit()
            return product_id
        except Error as e:
            print(f"[ProductManager] Error adding product: {e}")
            return None
        finally:
            cursor.close()
    
    def get_product(self, name_or_id: str) -> Optional[Dict]:
        """Find product by name or ID"""
        conn = self.db._get_connection()
        if not conn:
            return None
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT * FROM products 
                WHERE (name LIKE %s OR id = %s) AND is_active = TRUE
                LIMIT 1
            """, (f"%{name_or_id}%", name_or_id))
            return cursor.fetchone()
        except Error as e:
            print(f"[ProductManager] Error getting product: {e}")
            return None
        finally:
            cursor.close()
    
    def find_product_in_text(self, text: str) -> Optional[Dict]:
        """Find if text mentions any product"""
        conn = self.db._get_connection()
        if not conn:
            return None
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT id, name, price, description FROM products WHERE is_active = TRUE")
            products = cursor.fetchall()
            
            for product in products:
                if product['name'].lower() in text.lower():
                    return product
                
                # Check keywords
                cursor.execute("SELECT keywords FROM products WHERE id = %s", (product['id'],))
                row = cursor.fetchone()
                if row and row['keywords']:
                    keywords = json.loads(row['keywords']) if isinstance(row['keywords'], str) else row['keywords']
                    for kw in keywords:
                        if kw.lower() in text.lower():
                            return product
            
            return None
        except Error as e:
            print(f"[ProductManager] Error finding product: {e}")
            return None
        finally:
            cursor.close()
    
    def list_products(self, category: str = None) -> List[Dict]:
        """List all active products"""
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            if category:
                cursor.execute("SELECT * FROM products WHERE category = %s AND is_active = TRUE", (category,))
            else:
                cursor.execute("SELECT * FROM products WHERE is_active = TRUE")
            return cursor.fetchall()
        except Error as e:
            print(f"[ProductManager] Error listing products: {e}")
            return []
        finally:
            cursor.close()
    
    def format_for_post(self, product: Dict) -> str:
        """Format product info for social media post"""
        return f"""✨ **{product['name']}**

{product['description']}

💰 Price: ${product['price']:.2f}

👇 Drop a comment or DM for inquiries!

#{product['category'].replace(' ', '')} #MindFuel"""


# ============================================================================
# CUSTOMER MEMORY
# ============================================================================

class CustomerMemory:
    """Tracks customer history and builds profiles"""
    
    def __init__(self, db: CognitiveDatabaseManager):
        self.db = db
    
    def get_or_create_profile(self, platform_user_id: str, name: str = None) -> Dict:
        """Get existing profile or create new one"""
        conn = self.db._get_connection()
        if not conn:
            return {}
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT * FROM customer_profiles WHERE platform_user_id = %s", (platform_user_id,))
            profile = cursor.fetchone()
            
            if profile:
                return profile
            
            # Create new profile
            profile_id = str(uuid.uuid4())
            cursor.execute("""
                INSERT INTO customer_profiles (id, platform_user_id, name, total_interactions, last_interaction)
                VALUES (%s, %s, %s, 0, NOW())
            """, (profile_id, platform_user_id, name or 'Anonymous'))
            conn.commit()
            
            return {'id': profile_id, 'platform_user_id': platform_user_id, 'name': name or 'Anonymous'}
            
        except Error as e:
            print(f"[CustomerMemory] Error getting profile: {e}")
            return {}
        finally:
            cursor.close()
    
    def record_interaction(self, platform_user_id: str, interaction_type: str, 
                      content: str, sentiment: float = 0) -> bool:
        """Record a customer interaction - FIXED for Decimal/Float"""
        profile = self.get_or_create_profile(platform_user_id)
        if not profile:
            return False
        
        conn = self.db._get_connection()
        if not conn:
            return False
        
        cursor = conn.cursor()
        try:
            # Record interaction
            interaction_id = str(uuid.uuid4())
            cursor.execute("""
                INSERT INTO customer_interactions (id, customer_id, interaction_type, content, sentiment)
                VALUES (%s, %s, %s, %s, %s)
            """, (interaction_id, profile['id'], interaction_type, content[:1000], float(sentiment)))  # ← Convert to float
            
            # Update profile stats
            total = profile.get('total_interactions', 0) + 1
            old_avg = float(profile.get('avg_sentiment', 0))  # ← Convert to float
            new_avg = (old_avg * (total - 1) + float(sentiment)) / total if total > 1 else float(sentiment)  # ← Convert to float
            
            # Determine customer value
            value = self._calculate_value(total, new_avg)
            
            cursor.execute("""
                UPDATE customer_profiles 
                SET total_interactions = %s, avg_sentiment = %s, customer_value = %s, last_interaction = NOW()
                WHERE id = %s
            """, (total, new_avg, value, profile['id']))
            
            conn.commit()
            return True
            
        except Error as e:
            print(f"[CustomerMemory] Error recording interaction: {e}")
            return False
        finally:
            cursor.close()
    
    def get_customer_history(self, platform_user_id: str, limit: int = 5) -> List[Dict]:
        """Get customer's interaction history"""
        profile = self.get_or_create_profile(platform_user_id)
        if not profile:
            return []
        
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT interaction_type, content, sentiment, created_at
                FROM customer_interactions
                WHERE customer_id = %s
                ORDER BY created_at DESC
                LIMIT %s
            """, (profile['id'], limit))
            return cursor.fetchall()
        except Error as e:
            print(f"[CustomerMemory] Error getting history: {e}")
            return []
        finally:
            cursor.close()
    
    def _calculate_value(self, total_interactions: int, avg_sentiment: float) -> str:
        """Calculate customer value based on history"""
        if total_interactions > 10 and avg_sentiment > 0.5:
            return CustomerValue.HIGH.value
        elif total_interactions > 5 and avg_sentiment > 0:
            return CustomerValue.MEDIUM.value
        elif total_interactions > 2:
            return CustomerValue.LOW.value
        else:
            return CustomerValue.NEW.value


# ============================================================================
# GROWTH OPPORTUNITY DETECTOR
# ============================================================================

class GrowthOpportunityDetector:
    """Detects business opportunities from data"""
    
    def __init__(self, db: CognitiveDatabaseManager):
        self.db = db
    
    def get_pending_responses_count(self) -> int:
        """Get number of comments needing responses"""
        conn = self.db._get_connection()
        if not conn:
            return 0
        
        cursor = conn.cursor()
        try:
            # This assumes you have a business_comments table
            # If not, return 0
            cursor.execute("SELECT COUNT(*) FROM business_comments WHERE needs_response = TRUE AND response_generated IS NULL")
            result = cursor.fetchone()
            return result[0] if result else 0
        except:
            return 0
        finally:
            cursor.close()
    
    def get_sentiment_trend(self) -> Dict:
        """Get sentiment trend over time"""
        conn = self.db._get_connection()
        if not conn:
            return {'trend': 'stable', 'change': 0}
        
        cursor = conn.cursor()
        try:
            # Recent sentiment (last 7 days)
            cursor.execute("""
                SELECT AVG(sentiment) FROM customer_interactions 
                WHERE created_at >= NOW() - INTERVAL 7 DAY
            """)
            recent = cursor.fetchone()[0] or 0
            
            # Older sentiment (previous 7 days)
            cursor.execute("""
                SELECT AVG(sentiment) FROM customer_interactions 
                WHERE created_at >= NOW() - INTERVAL 14 DAY 
                AND created_at < NOW() - INTERVAL 7 DAY
            """)
            older = cursor.fetchone()[0] or 0
            
            change = recent - older
            
            if change > 0.1:
                trend = "improving"
            elif change < -0.1:
                trend = "declining"
            else:
                trend = "stable"
            
            return {'trend': trend, 'change': round(change, 2), 'current': round(recent, 2)}
        except:
            return {'trend': 'stable', 'change': 0, 'current': 0}
        finally:
            cursor.close()
    
    def get_top_topics(self, limit: int = 5) -> List[Dict]:
        """Get most discussed topics"""
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT intent_type, COUNT(*) as count
                FROM comment_analysis_cache
                GROUP BY intent_type
                ORDER BY count DESC
                LIMIT %s
            """, (limit,))
            return cursor.fetchall()
        except:
            return []
        finally:
            cursor.close()
    
    def generate_recommendations(self) -> List[str]:
        """Generate actionable growth recommendations"""
        recommendations = []
        
        pending = self.get_pending_responses_count()
        if pending > 5:
            recommendations.append(f"📬 You have {pending} pending comments. Respond within 24 hours to boost engagement.")
        elif pending > 2:
            recommendations.append(f"📬 You have {pending} pending responses. Try to reply today.")
        
        sentiment = self.get_sentiment_trend()
        if sentiment['trend'] == 'declining' and sentiment['change'] < -0.2:
            recommendations.append("⚠️ Customer sentiment is declining. Consider addressing recent concerns in your next post.")
        
        topics = self.get_top_topics(3)
        if topics:
            top_intent = topics[0].get('intent_type', 'general')
            if top_intent == 'question':
                recommendations.append("📝 Customers are asking questions. Create an FAQ post or video.")
            elif top_intent == 'complaint':
                recommendations.append("🔧 Multiple complaints detected. Review your customer service process.")
            elif top_intent == 'praise':
                recommendations.append("🌟 Great positive feedback! Share testimonials in your next post.")
        
        if not recommendations:
            recommendations.append("✅ Your engagement is healthy! Keep posting consistently to maintain growth.")
        
        return recommendations


# ============================================================================
# MAIN COGNITIVE MODULES INTEGRATION CLASS
# ============================================================================

class BusinessCognitiveModules:
    """
    Main integration class for all cognitive modules.
    Use this to add intelligence to your Business Intelligence Engine.
    """
    
    def __init__(self, db_config: Dict, groq_client):
        """
        Initialize all cognitive modules
        
        Args:
            db_config: MySQL database configuration
            groq_client: Your existing Groq client (from Fast ChatBot)
        """
        # Initialize database
        self.db = CognitiveDatabaseManager(db_config)
        self.db.init_cognitive_tables()
        
        # USE THE PROVIDED GROQ CLIENT - don't create new one
        self.groq = groq_client  # ← Just use what's passed in
        
        # Initialize modules with the provided client
        self.intent_classifier = IntentClassifier(self.groq, self.db)
        self.reply_generator = HumanLikeReplyGenerator(self.groq)
        self.product_manager = ProductManager(self.db)
        self.customer_memory = CustomerMemory(self.db)
        self.opportunity_detector = GrowthOpportunityDetector(self.db)
        
        print("✅ Business Cognitive Modules initialized")
    
    def analyze_comment(self, comment_text: str) -> Dict:
        """
        Analyze a comment to understand intent and sentiment
        
        Args:
            comment_text: The comment text to analyze
        
        Returns:
            Dict with intent, sentiment, urgency, topic, needs_response
        """
        return self.intent_classifier.classify(comment_text)
    
    def generate_reply(self, comment_text: str, customer_name: str = None, 
                      commenter_id: str = None) -> str:
        """
        Generate a human-like reply to a comment
        
        Args:
            comment_text: The comment to reply to
            customer_name: Customer's name (if known)
            commenter_id: Customer's platform ID (to check history)
        
        Returns:
            Generated reply text
        """
        # Get customer history if ID provided
        customer_history = []
        product_info = None
        
        if commenter_id:
            customer_history = self.customer_memory.get_customer_history(commenter_id)
        
        # Check if comment mentions a product
        product_info = self.product_manager.find_product_in_text(comment_text)
        
        return self.reply_generator.generate(
            comment_text, customer_name, product_info, customer_history
        )
    
    def process_comment(self, comment_text: str, commenter_name: str = None,
                       commenter_id: str = None, post_id: str = None,
                       auto_record: bool = True) -> Dict:
        """
        Complete comment processing: analyze + generate reply + record customer
        
        Args:
            comment_text: The comment text
            commenter_name: Customer's name
            commenter_id: Customer's platform ID
            post_id: ID of the post the comment is on
            auto_record: Whether to automatically record customer interaction
        
        Returns:
            Dict with analysis, suggested_reply, and metadata
        """
        # Step 1: Analyze
        analysis = self.analyze_comment(comment_text)
        
        # Step 2: Generate reply if needed
        suggested_reply = None
        if analysis.get('needs_response', True):
            suggested_reply = self.generate_reply(
                comment_text, commenter_name, commenter_id
            )
        
        # Step 3: Record customer interaction
        if auto_record and commenter_id:
            self.customer_memory.record_interaction(
                commenter_id, 'comment', comment_text, analysis.get('sentiment', 0)
            )
        
        return {
            'analysis': analysis,
            'suggested_reply': suggested_reply,
            'commenter_id': commenter_id,
            'post_id': post_id,
            'confidence': analysis.get('confidence', 0.7)
        }
    
    def add_product(self, name: str, description: str, price: float,
                   category: str = "general", image_urls: List[str] = None,
                   stock: int = 0, keywords: List[str] = None) -> str:
        """Add a product to catalog"""
        return self.product_manager.add_product(
            name, description, price, category, image_urls, stock, keywords
        )
    
    def get_product(self, name: str) -> Optional[Dict]:
        """Get product by name"""
        return self.product_manager.get_product(name)
    
    def list_products(self, category: str = None) -> List[Dict]:
        """List all products"""
        return self.product_manager.list_products(category)
    
    def get_customer_profile(self, platform_user_id: str) -> Dict:
        """Get customer profile"""
        return self.customer_memory.get_or_create_profile(platform_user_id)
    
    def get_customer_history(self, platform_user_id: str, limit: int = 5) -> List[Dict]:
        """Get customer interaction history"""
        return self.customer_memory.get_customer_history(platform_user_id, limit)
    
    def get_growth_recommendations(self) -> List[str]:
        """Get actionable growth recommendations"""
        return self.opportunity_detector.generate_recommendations()
    
    def get_business_health(self) -> Dict:
        """Get overall business health metrics"""
        sentiment = self.opportunity_detector.get_sentiment_trend()
        pending = self.opportunity_detector.get_pending_responses_count()
        
        health_score = 70  # Base score
        if sentiment['trend'] == 'improving':
            health_score += 10
        elif sentiment['trend'] == 'declining':
            health_score -= 15
        
        if pending > 10:
            health_score -= 20
        elif pending > 5:
            health_score -= 10
        
        return {
            'score': max(0, min(100, health_score)),
            'sentiment_trend': sentiment,
            'pending_responses': pending,
            'status': 'healthy' if health_score >= 60 else 'needs_attention'
        }


# ============================================================================
# INTEGRATION FUNCTION FOR YOUR BUSINESS INTELLIGENCE ENGINE
# ============================================================================

def integrate_cognitive_modules(business_engine, db_config: Dict, groq_client):
    """
    Integrate cognitive modules using your EXISTING Groq client
    
    Args:
        business_engine: Your BusinessIntelligenceEngine instance
        db_config: MySQL database configuration
        groq_client: Your existing Groq client (from Fast ChatBot)
    """
    try:
        cognitive = BusinessCognitiveModules(db_config, groq_client)  # ← Pass client, not API key
        
        # Attach to your business engine
        business_engine.cognitive = cognitive
        
        # Add convenience methods
        business_engine.analyze_comment = cognitive.analyze_comment
        business_engine.generate_reply = cognitive.generate_reply
        business_engine.process_comment = cognitive.process_comment
        business_engine.add_product = cognitive.add_product
        business_engine.get_product = cognitive.get_product
        business_engine.list_products = cognitive.list_products
        business_engine.get_growth_recommendations = cognitive.get_growth_recommendations
        business_engine.get_business_health = cognitive.get_business_health
        
        print("✅ Cognitive modules integrated into Business Intelligence Engine")
        return cognitive
        
    except Exception as e:
        print(f"❌ Failed to integrate cognitive modules: {e}")
        return None
    

# ============================================================================
# EXAMPLE USAGE
# ============================================================================

if __name__ == "__main__":
    from backend.chatbot_business import BusinessGroqClient
    from backend.confic import GroqAPIKey_for_Business
    
    db_config = {
        'host': 'localhost',
        'user': 'jarvis_user',
        'password': 'jarvis_password123',
        'database': 'jarvis_database',
        'port': 3306
    }
    
    # Create a Groq client (same as Business ChatBot uses)
    groq_client = BusinessGroqClient(GroqAPIKey_for_Business)
    
    # Pass the client
    cognitive = BusinessCognitiveModules(db_config, groq_client)
    
    # Rest of test code...
    # Test comment analysis
    comment = "How much does your product cost? I'm really interested!"
    result = cognitive.process_comment(comment, "John Doe", "user_123")
    
    print("\n" + "="*60)
    print("📊 COMMENT ANALYSIS RESULT")
    print("="*60)
    print(f"Comment: {comment}")
    print(f"\nAnalysis:")
    print(f"  Intent: {result['analysis']['intent']}")
    print(f"  Sentiment: {result['analysis']['sentiment']}")
    print(f"  Urgency: {result['analysis']['urgency']}")
    print(f"  Needs Response: {result['analysis']['needs_response']}")
    print(f"\nSuggested Reply:\n{result['suggested_reply']}")
    
    # Test growth recommendations
    print("\n" + "="*60)
    print("📈 GROWTH RECOMMENDATIONS")
    print("="*60)
    for rec in cognitive.get_growth_recommendations():
        print(f"  • {rec}")
    
    # Test business health
    health = cognitive.get_business_health()
    print(f"\n🏥 BUSINESS HEALTH: {health['score']}/100 - {health['status']}")