"""
===============================================================================
GROWTH ENGINE v2.0 - ORGANIC MARKETING & SEO INTELLIGENCE SYSTEM
WITH BUSINESS INSIGHTS INTEGRATION
===============================================================================
Enterprise-grade organic growth engine that uses Marketing & SEO ChatBot
for all content generation, keyword research, and strategy optimization.
Now with comprehensive business insights from Facebook page analytics.
===============================================================================
"""

import sys
sys.path.append("D:/python/jervis")

import json
import logging
import traceback
from typing import Dict, List, Optional
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

from backend.marketing_agent.chatbot_marketing_seo import (
    MarketingSEOChatBot,
    MarketingDatabaseManager,
    MarketingGroqClient,
    MYSQL_CONFIG as MARKETING_MYSQL_CONFIG
)

logger = logging.getLogger(__name__)


# ============================================================================
# BUSINESS INSIGHTS ANALYZER - NEW MODULE
# ============================================================================

class BusinessInsightsAnalyzer:
    """
    Analyzes business_insights table to generate growth strategies
    """
    
    def __init__(self, db_manager):
        self.db = db_manager
        self.logger = logging.getLogger(f"{__name__}.InsightsAnalyzer")
    
    def get_page_summary(self, days: int = 30) -> Dict:
        """
        Get overall page performance summary from business_insights
        
        Args:
            days: Number of days to analyze
        
        Returns:
            Dict with page summary metrics
        """
        conn = self.db._get_connection()
        if not conn:
            return {'error': 'Database connection failed'}
        
        cursor = conn.cursor(dictionary=True)
        try:
            # Get page-level insights (post_id is the page ID itself)
            since_date = datetime.now() - timedelta(days=days)
            
            cursor.execute("""
                SELECT 
                    COUNT(DISTINCT post_id) as total_posts,
                    SUM(impressions) as total_impressions,
                    AVG(impressions) as avg_impressions,
                    SUM(likes_count) as total_likes,
                    SUM(reactions_count) as total_reactions,
                    SUM(clicks) as total_clicks,
                    SUM(positive_feedback) as total_positive_feedback,
                    SUM(negative_feedback) as total_negative_feedback,
                    AVG(engagement_rate) as avg_engagement_rate
                FROM (
                    SELECT 
                        post_id,
                        impressions,
                        likes_count,
                        reactions_count,
                        clicks,
                        positive_feedback,
                        negative_feedback,
                        CASE 
                            WHEN impressions > 0 THEN (reactions_count + comments_count + shares_count) * 100.0 / impressions
                            ELSE 0 
                        END as engagement_rate
                    FROM business_insights 
                    WHERE platform = 'facebook' 
                    AND posted_at >= %s
                    AND post_id NOT LIKE '%page%'
                ) as post_metrics
            """, (since_date,))
            
            result = cursor.fetchone()
            
            # Calculate trends
            trends = self._calculate_trends(days, cursor)
            
            return {
                'period_days': days,
                'total_posts': result['total_posts'] or 0,
                'total_impressions': result['total_impressions'] or 0,
                'avg_impressions_per_post': round((result['avg_impressions'] or 0), 0),
                'total_likes': result['total_likes'] or 0,
                'total_reactions': result['total_reactions'] or 0,
                'total_clicks': result['total_clicks'] or 0,
                'total_positive_feedback': result['total_positive_feedback'] or 0,
                'total_negative_feedback': result['total_negative_feedback'] or 0,
                'avg_engagement_rate': round((result['avg_engagement_rate'] or 0), 2),
                'trends': trends
            }
            
        except Exception as e:
            self.logger.error(f"Error getting page summary: {e}")
            return {'error': str(e)}
        finally:
            cursor.close()
    
    def _calculate_trends(self, days: int, cursor) -> Dict:
        """Calculate performance trends over time"""
        try:
            # Split into two periods
            mid_point = datetime.now() - timedelta(days=days//2)
            
            cursor.execute("""
                SELECT 
                    CASE 
                        WHEN posted_at < %s THEN 'older'
                        ELSE 'recent'
                    END as period,
                    COUNT(*) as post_count,
                    AVG(impressions) as avg_impressions,
                    AVG(CASE 
                        WHEN impressions > 0 THEN (reactions_count + comments_count + shares_count) * 100.0 / impressions
                        ELSE 0 
                    END) as avg_engagement
                FROM business_insights 
                WHERE platform = 'facebook' 
                AND posted_at >= DATE_SUB(NOW(), INTERVAL %s DAY)
                AND post_id NOT LIKE '%page%'
                GROUP BY period
            """, (mid_point, days))
            
            periods = cursor.fetchall()
            
            older = next((p for p in periods if p['period'] == 'older'), None)
            recent = next((p for p in periods if p['period'] == 'recent'), None)
            
            if older and recent:
                impression_change = ((recent['avg_impressions'] - older['avg_impressions']) / older['avg_impressions']) * 100 if older['avg_impressions'] > 0 else 0
                engagement_change = ((recent['avg_engagement'] - older['avg_engagement']) / older['avg_engagement']) * 100 if older['avg_engagement'] > 0 else 0
                
                return {
                    'impression_trend': round(impression_change, 1),
                    'engagement_trend': round(engagement_change, 1),
                    'is_improving': impression_change > 0 and engagement_change > 0
                }
            
            return {'impression_trend': 0, 'engagement_trend': 0, 'is_improving': False}
            
        except Exception as e:
            self.logger.error(f"Error calculating trends: {e}")
            return {'impression_trend': 0, 'engagement_trend': 0, 'is_improving': False}
    
    def get_top_performing_posts(self, limit: int = 10, metric: str = 'engagement_rate') -> List[Dict]:
        """
        Get top performing posts based on specified metric
        
        Args:
            limit: Number of posts to return
            metric: 'engagement_rate', 'impressions', 'likes', 'clicks'
        
        Returns:
            List of top performing posts
        """
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            metric_mapping = {
                'engagement_rate': '(reactions_count + comments_count + shares_count) * 100.0 / NULLIF(impressions, 0)',
                'impressions': 'impressions',
                'likes': 'likes_count',
                'clicks': 'clicks'
            }
            
            order_by = metric_mapping.get(metric, 'engagement_rate DESC')
            
            cursor.execute(f"""
                SELECT 
                    post_id,
                    post_content,
                    posted_at,
                    impressions,
                    likes_count,
                    reactions_count,
                    comments_count,
                    shares_count,
                    clicks,
                    CASE 
                        WHEN impressions > 0 THEN (reactions_count + comments_count + shares_count) * 100.0 / impressions
                        ELSE 0 
                    END as engagement_rate,
                    positive_feedback,
                    negative_feedback
                FROM business_insights 
                WHERE platform = 'facebook' 
                AND post_id NOT LIKE '%page%'
                AND impressions > 0
                ORDER BY {order_by} DESC
                LIMIT %s
            """, (limit,))
            
            return cursor.fetchall()
            
        except Exception as e:
            self.logger.error(f"Error getting top posts: {e}")
            return []
        finally:
            cursor.close()
    
    def get_low_performing_posts(self, limit: int = 10) -> List[Dict]:
        """
        Get low performing posts for improvement opportunities
        """
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT 
                    post_id,
                    post_content,
                    posted_at,
                    impressions,
                    likes_count,
                    reactions_count,
                    comments_count,
                    shares_count,
                    clicks,
                    CASE 
                        WHEN impressions > 0 THEN (reactions_count + comments_count + shares_count) * 100.0 / impressions
                        ELSE 0 
                    END as engagement_rate
                FROM business_insights 
                WHERE platform = 'facebook' 
                AND post_id NOT LIKE '%page%'
                AND impressions > 0
                ORDER BY engagement_rate ASC
                LIMIT %s
            """, (limit,))
            
            return cursor.fetchall()
            
        except Exception as e:
            self.logger.error(f"Error getting low posts: {e}")
            return []
        finally:
            cursor.close()
    
    def get_best_posting_times(self) -> Dict:
        """
        Analyze best posting times based on engagement
        """
        conn = self.db._get_connection()
        if not conn:
            return {}
        
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT 
                    HOUR(posted_at) as hour,
                    DAYOFWEEK(posted_at) as day_of_week,
                    COUNT(*) as post_count,
                    AVG(impressions) as avg_impressions,
                    AVG(CASE 
                        WHEN impressions > 0 THEN (reactions_count + comments_count + shares_count) * 100.0 / impressions
                        ELSE 0 
                    END) as avg_engagement
                FROM business_insights 
                WHERE platform = 'facebook' 
                AND post_id NOT LIKE '%page%'
                AND impressions > 0
                GROUP BY hour, day_of_week
                HAVING post_count >= 2
                ORDER BY avg_engagement DESC
                LIMIT 10
            """)
            
            results = cursor.fetchall()
            
            if results:
                best = results[0]
                return {
                    'best_hour': best['hour'],
                    'best_day': self._get_day_name(best['day_of_week']),
                    'avg_engagement': round(best['avg_engagement'], 2),
                    'top_times': [
                        {
                            'hour': r['hour'],
                            'day': self._get_day_name(r['day_of_week']),
                            'engagement': round(r['avg_engagement'], 2)
                        }
                        for r in results[:5]
                    ]
                }
            
            return {'best_hour': 18, 'best_day': 'Wednesday', 'avg_engagement': 0}
            
        except Exception as e:
            self.logger.error(f"Error getting best times: {e}")
            return {'best_hour': 18, 'best_day': 'Wednesday', 'avg_engagement': 0}
        finally:
            cursor.close()
    
    def _get_day_name(self, day_num: int) -> str:
        """Convert MySQL day number to day name"""
        days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
        return days[day_num - 1] if 1 <= day_num <= 7 else 'Unknown'
    
    def get_content_type_performance(self) -> List[Dict]:
        """
        Analyze which content types perform best
        """
        conn = self.db._get_connection()
        if not conn:
            return []
        
        cursor = conn.cursor(dictionary=True)
        try:
            # Use post_type from business_insights if available
            cursor.execute("""
                SELECT 
                    post_type,
                    COUNT(*) as post_count,
                    AVG(impressions) as avg_impressions,
                    AVG(likes_count) as avg_likes,
                    AVG(comments_count) as avg_comments,
                    AVG(shares_count) as avg_shares,
                    AVG(CASE 
                        WHEN impressions > 0 THEN (reactions_count + comments_count + shares_count) * 100.0 / impressions
                        ELSE 0 
                    END) as avg_engagement
                FROM business_insights 
                WHERE platform = 'facebook' 
                AND post_id NOT LIKE '%page%'
                AND post_type IS NOT NULL
                AND post_type != ''
                GROUP BY post_type
                ORDER BY avg_engagement DESC
            """)
            
            return cursor.fetchall()
            
        except Exception as e:
            self.logger.error(f"Error getting content type performance: {e}")
            return []
        finally:
            cursor.close()
    
    def get_growth_recommendations(self) -> List[Dict]:
        """
        Generate AI-powered growth recommendations based on insights
        """
        # Get current performance data
        summary = self.get_page_summary(30)
        top_posts = self.get_top_performing_posts(5)
        low_posts = self.get_low_performing_posts(5)
        best_times = self.get_best_posting_times()
        
        recommendations = []
        
        # Analyze trends
        if summary.get('trends', {}).get('is_improving'):
            recommendations.append({
                'priority': 'high',
                'category': 'trend_analysis',
                'recommendation': 'Your page is showing positive growth trends. Double down on what\'s working!',
                'action_items': [
                    'Analyze top 5 performing posts and identify common patterns',
                    'Increase posting frequency by 20%',
                    'Share successful posts to relevant groups'
                ]
            })
        else:
            recommendations.append({
                'priority': 'high',
                'category': 'trend_analysis',
                'recommendation': 'Your engagement is declining. Need strategy adjustment.',
                'action_items': [
                    'Review top performing posts from last 90 days',
                    'Experiment with different content formats (videos, carousels)',
                    'Post during peak engagement hours (around ' + str(best_times.get('best_hour', 18)) + ':00)'
                ]
            })
        
        # Posting time optimization
        if best_times.get('best_hour'):
            recommendations.append({
                'priority': 'medium',
                'category': 'timing_optimization',
                'recommendation': f"Schedule posts for {best_times['best_day']} at {best_times['best_hour']}:00 for maximum engagement",
                'action_items': [
                    f'Use scheduling tools to post at {best_times["best_hour"]}:00',
                    f'Focus on {best_times["best_day"]} as primary posting day',
                    'Test posting 1 hour before/after optimal time'
                ]
            })
        
        # Content improvement
        if top_posts:
            top_content = top_posts[0]
            recommendations.append({
                'priority': 'high',
                'category': 'content_optimization',
                'recommendation': f'Your best post had {top_content["engagement_rate"]:.1f}% engagement rate. Learn from it!',
                'action_items': [
                    'Analyze the hook and opening sentence structure',
                    'Note the content length and format',
                    'Study the call-to-action used',
                    f'Create 3 similar posts this week'
                ]
            })
        
        # Low performing posts analysis
        if low_posts:
            recommendations.append({
                'priority': 'medium',
                'category': 'content_improvement',
                'recommendation': f'Your lowest performing posts have < {low_posts[0]["engagement_rate"]:.1f}% engagement. Time to refresh!',
                'action_items': [
                    'Repurpose low-performing posts with better visuals',
                    'Add engaging questions to encourage comments',
                    'Test different headlines and hooks',
                    'Consider boosting top performer instead'
                ]
            })
        
        return recommendations


# ============================================================================
# ENHANCED GROWTH ENGINE
# ============================================================================

class GrowthEngine:
    """
    Enhanced Growth Engine with Business Insights integration
    """
    
    def __init__(self, db_config: Dict, groq_client, reasoning_engine=None):
        """
        Initialize Growth Engine with Marketing & SEO ChatBot and Insights
        """
        self.db_config = db_config
        self.groq = groq_client
        self.reasoning_engine = reasoning_engine
        
        # Initialize Marketing & SEO ChatBot
        self.marketing_db = MarketingDatabaseManager(db_config)
        self.marketing_db.connect()
        self.marketing_db.init_marketing_tables()
        
        # Initialize Business Insights Analyzer
        self.insights_analyzer = BusinessInsightsAnalyzer(self.marketing_db)
        
        # Create Groq client wrapper if needed
        if hasattr(groq_client, 'get_completion'):
            self.marketing_groq = groq_client
        else:
            class GroqWrapper:
                def __init__(self, client):
                    self.client = client
                def get_completion(self, messages, max_tokens, temperature):
                    if hasattr(self.client, 'get_completion'):
                        return self.client.get_completion(messages, max_tokens, temperature)
                    return ""
            
            self.marketing_groq = groq_client
        
        # Initialize the Marketing SEO ChatBot
        self.marketing_chatbot = MarketingSEOChatBot(
            db_manager=self.marketing_db,
            groq_client=self.marketing_groq,
            assistant_name="GrowthEngine"
        )
        
        # Set default session
        self.marketing_chatbot.set_session("growth_engine", "default")
        
        self.logger = logging.getLogger(f"{__name__}.GrowthEngine")
        self.logger.info("✅ Growth Engine v2.0 initialized with Business Insights")
    
    # ============================================================================
    # NEW METHODS - BUSINESS INSIGHTS INTEGRATION
    # ============================================================================
    
    def analyze_page_growth(self, days: int = 30) -> Dict:
        """
        Comprehensive page growth analysis using business_insights
        
        Args:
            days: Number of days to analyze
        
        Returns:
            Dict with growth analysis and recommendations
        """
        self.logger.info(f"📊 Analyzing page growth for last {days} days...")
        
        # Get all insights data
        summary = self.insights_analyzer.get_page_summary(days)
        top_posts = self.insights_analyzer.get_top_performing_posts(5)
        low_posts = self.insights_analyzer.get_low_performing_posts(5)
        best_times = self.insights_analyzer.get_best_posting_times()
        recommendations = self.insights_analyzer.get_growth_recommendations()
        content_performance = self.insights_analyzer.get_content_type_performance()
        
        # Calculate growth metrics
        growth_rate = self._calculate_growth_rate(days)
        
        analysis = {
            'period_days': days,
            'summary': summary,
            'growth_rate': growth_rate,
            'top_performing_posts': top_posts,
            'low_performing_posts': low_posts,
            'best_posting_times': best_times,
            'content_type_performance': content_performance,
            'recommendations': recommendations,
            'overall_health': self._assess_page_health(summary, growth_rate)
        }
        
        # Log the analysis
        self.marketing_db.log_growth_action(
            "page_analysis", "facebook", "growth_analysis",
            metrics={
                "total_impressions": summary.get('total_impressions', 0),
                "avg_engagement": summary.get('avg_engagement_rate', 0),
                "growth_rate": growth_rate.get('weekly_growth', 0)
            }
        )
        
        return analysis
    
    def _calculate_growth_rate(self, days: int = 30) -> Dict:
        """
        Calculate growth rate over time periods
        """
        conn = self.marketing_db._get_connection()
        if not conn:
            return {'weekly_growth': 0, 'monthly_growth': 0}
        
        cursor = conn.cursor(dictionary=True)
        try:
            # Get weekly breakdown
            cursor.execute("""
                SELECT 
                    WEEK(posted_at) as week_num,
                    SUM(impressions) as weekly_impressions,
                    AVG(CASE 
                        WHEN impressions > 0 THEN (reactions_count + comments_count + shares_count) * 100.0 / impressions
                        ELSE 0 
                    END) as weekly_engagement
                FROM business_insights 
                WHERE platform = 'facebook' 
                AND post_id NOT LIKE '%page%'
                AND posted_at >= DATE_SUB(NOW(), INTERVAL %s DAY)
                GROUP BY week_num
                ORDER BY week_num DESC
                LIMIT 4
            """, (days,))
            
            weeks = cursor.fetchall()
            
            if len(weeks) >= 2:
                current_week = weeks[0]
                previous_week = weeks[1]
                
                impression_growth = ((current_week['weekly_impressions'] - previous_week['weekly_impressions']) / 
                                    previous_week['weekly_impressions']) * 100 if previous_week['weekly_impressions'] > 0 else 0
                
                engagement_growth = ((current_week['weekly_engagement'] - previous_week['weekly_engagement']) / 
                                    previous_week['weekly_engagement']) * 100 if previous_week['weekly_engagement'] > 0 else 0
                
                return {
                    'weekly_growth': round(impression_growth, 1),
                    'engagement_growth': round(engagement_growth, 1),
                    'trend': 'up' if impression_growth > 0 else 'down',
                    'current_week_impressions': current_week['weekly_impressions'] or 0,
                    'previous_week_impressions': previous_week['weekly_impressions'] or 0
                }
            
            return {'weekly_growth': 0, 'engagement_growth': 0, 'trend': 'stable'}
            
        except Exception as e:
            self.logger.error(f"Error calculating growth rate: {e}")
            return {'weekly_growth': 0, 'engagement_growth': 0, 'trend': 'stable'}
        finally:
            cursor.close()
    
    def _assess_page_health(self, summary: Dict, growth_rate: Dict) -> Dict:
        """
        Assess overall page health based on metrics
        """
        engagement_rate = summary.get('avg_engagement_rate', 0)
        growth_trend = growth_rate.get('trend', 'stable')
        
        # Health scoring (0-100)
        score = 50  # Base score
        
        # Engagement score (up to 30 points)
        if engagement_rate >= 5:
            score += 30
        elif engagement_rate >= 3:
            score += 20
        elif engagement_rate >= 1:
            score += 10
        
        # Growth trend score (up to 20 points)
        if growth_trend == 'up':
            score += 20
        elif growth_trend == 'stable':
            score += 10
        
        # Impression volume (up to 20 points)
        total_impressions = summary.get('total_impressions', 0)
        if total_impressions > 10000:
            score += 20
        elif total_impressions > 5000:
            score += 15
        elif total_impressions > 1000:
            score += 10
        
        # Determine status
        if score >= 80:
            status = 'excellent'
            message = 'Your page is performing exceptionally well! Keep up the great work!'
        elif score >= 60:
            status = 'good'
            message = 'Good performance with room for improvement in engagement.'
        elif score >= 40:
            status = 'fair'
            message = 'Fair performance. Focus on increasing engagement and posting consistently.'
        else:
            status = 'needs_attention'
            message = 'Page needs immediate attention. Review content strategy and posting frequency.'
        
        return {
            'score': score,
            'status': status,
            'message': message,
            'engagement_rate': engagement_rate,
            'growth_trend': growth_trend
        }
    
    def generate_growth_plan(self, days: int = 30) -> Dict:
        """
        Generate a detailed growth plan based on insights
        
        Args:
            days: Planning horizon in days
        
        Returns:
            Dict with structured growth plan
        """
        # Get current performance
        analysis = self.analyze_page_growth(days)
        recommendations = analysis.get('recommendations', [])
        best_times = analysis.get('best_posting_times', {})
        
        # Generate weekly action plan
        weekly_plan = self._generate_weekly_plan(analysis)
        
        # Generate content calendar suggestions
        content_calendar = self._generate_content_calendar(analysis)
        
        # Generate specific KPIs to track
        kpis = self._generate_kpis(analysis)
        
        growth_plan = {
            'plan_name': f'Growth Plan - {datetime.now().strftime("%B %Y")}',
            'period_days': days,
            'current_health': analysis.get('overall_health', {}),
            'priority_recommendations': recommendations[:3] if recommendations else [],
            'weekly_action_plan': weekly_plan,
            'content_calendar': content_calendar,
            'kpis_to_track': kpis,
            'estimated_impact': self._estimate_plan_impact(analysis)
        }
        
        # Store plan in database
        self._save_growth_plan(growth_plan)
        
        return growth_plan
    
    def _generate_weekly_plan(self, analysis: Dict) -> List[Dict]:
        """
        Generate week-by-week action plan
        """
        weekly_plan = []
        
        # Week 1: Foundation and cleanup
        weekly_plan.append({
            'week': 1,
            'focus': 'Content Audit & Strategy Reset',
            'actions': [
                'Review last 30 days of content performance',
                'Delete or hide lowest performing 10% of posts',
                'Identify 5 best performing content types',
                'Set up posting schedule based on best times',
                'Create content templates for each content type'
            ],
            'expected_outcome': 'Clear understanding of what works'
        })
        
        # Week 2: Consistent posting
        weekly_plan.append({
            'week': 2,
            'focus': 'Consistent High-Quality Posting',
            'actions': [
                'Post 5-7 times this week',
                'Use best posting times: ' + str(analysis.get('best_posting_times', {}).get('best_hour', 18)) + ':00',
                'Include engaging questions in every post',
                'Respond to all comments within 1 hour',
                'Share 2 user-generated content pieces'
            ],
            'expected_outcome': 'Increased engagement rate by 20%'
        })
        
        # Week 3: Experimentation
        weekly_plan.append({
            'week': 3,
            'focus': 'Content Format Experimentation',
            'actions': [
                'Create 2 video posts',
                'Create 2 carousel posts',
                'Run 1 poll/survey',
                'Share 1 behind-the-scenes post',
                'Collaborate with 1 partner page'
            ],
            'expected_outcome': 'Identify new winning formats'
        })
        
        # Week 4: Amplification
        weekly_plan.append({
            'week': 4,
            'focus': 'Amplify Best Performers',
            'actions': [
                'Boost top 3 performing posts from week 2-3',
                'Share best posts in 5 relevant Facebook groups',
                'Create 1 Facebook event',
                'Run engagement campaign (comment to win)',
                'Analyze and document learnings'
            ],
            'expected_outcome': 'Reach 10,000+ new users'
        })
        
        return weekly_plan
    
    def _generate_content_calendar(self, analysis: Dict) -> List[Dict]:
        """
        Generate content calendar suggestions
        """
        best_times = analysis.get('best_posting_times', {})
        best_hour = best_times.get('best_hour', 18)
        best_day = best_times.get('best_day', 'Wednesday')
        
        content_types = [
            {'type': 'educational', 'topic': 'industry tips and insights'},
            {'type': 'engagement', 'topic': 'ask questions to your audience'},
            {'type': 'inspirational', 'topic': 'success stories and motivation'},
            {'type': 'promotional', 'topic': 'product/service highlights (20% only)'},
            {'type': 'entertainment', 'topic': 'fun facts and behind-the-scenes'}
        ]
        
        calendar = []
        for i, content in enumerate(content_types):
            calendar.append({
                'day': i + 1,
                'posting_time': f"{best_hour}:00",
                'preferred_day': best_day if i == 0 else None,
                'content_type': content['type'],
                'topic_focus': content['topic'],
                'suggested_hook': self._generate_content_hook(content['type'])
            })
        
        return calendar
    
    def _generate_content_hook(self, content_type: str) -> str:
        """Generate a sample hook for content type"""
        hooks = {
            'educational': "Did you know that 80% of people...",
            'engagement': "What's your biggest challenge with...",
            'inspirational': "From zero to hero: How [Name] achieved...",
            'promotional': "Limited time offer! Our best-selling...",
            'entertainment': "You won't believe what happened when..."
        }
        return hooks.get(content_type, "Here's something you'll love...")
    
    def _generate_kpis(self, analysis: Dict) -> List[Dict]:
        """
        Generate specific KPIs to track for growth
        """
        current_engagement = analysis.get('summary', {}).get('avg_engagement_rate', 0)
        
        return [
            {
                'metric': 'Engagement Rate',
                'current': f"{current_engagement}%",
                'target': f"{current_engagement + 2}%",
                'increase_target': '+2%',
                'how_to_track': 'Weekly report from business_insights'
            },
            {
                'metric': 'Weekly Impressions',
                'current': f"{analysis.get('growth_rate', {}).get('current_week_impressions', 0):,}",
                'target': f"{int(analysis.get('growth_rate', {}).get('current_week_impressions', 0) * 1.3):,}",
                'increase_target': '+30%',
                'how_to_track': 'Facebook Page Insights dashboard'
            },
            {
                'metric': 'Posting Frequency',
                'current': f"{analysis.get('summary', {}).get('total_posts', 0) / 4:.1f} posts/week",
                'target': '5-7 posts/week',
                'increase_target': '+2 posts/week',
                'how_to_track': 'Content calendar tracker'
            },
            {
                'metric': 'Response Time',
                'current': 'Auto-reply enabled',
                'target': '< 5 minutes',
                'increase_target': 'Fast responses',
                'how_to_track': 'Facebook Page response time'
            }
        ]
    
    def _estimate_plan_impact(self, analysis: Dict) -> Dict:
        """
        Estimate potential impact of following the growth plan
        """
        current_impressions = analysis.get('summary', {}).get('total_impressions', 0)
        
        return {
            'projected_30day_impressions': int(current_impressions * 1.5),
            'projected_engagement_improvement': '+2-3%',
            'projected_follower_growth': '+15-20%',
            'confidence_level': 'Medium',
            'key_assumptions': [
                'Consistent posting 5-7x per week',
                'Following best posting times',
                'Engaging with all comments',
                'Creating high-quality content'
            ]
        }
    
    def _save_growth_plan(self, growth_plan: Dict):
        """
        Save growth plan to database for tracking
        """
        conn = self.marketing_db._get_connection()
        if not conn:
            return
        
        cursor = conn.cursor()
        try:
            # Create growth_plans table if not exists
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS growth_plans (
                    id VARCHAR(100) PRIMARY KEY,
                    plan_name VARCHAR(255),
                    plan_data JSON,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    status VARCHAR(50) DEFAULT 'active',
                    INDEX idx_status (status),
                    INDEX idx_created (created_at)
                )
            """)
            conn.commit()
            
            # Insert plan
            import uuid
            plan_id = str(uuid.uuid4())
            cursor.execute("""
                INSERT INTO growth_plans (id, plan_name, plan_data, status)
                VALUES (%s, %s, %s, 'active')
            """, (plan_id, growth_plan['plan_name'], json.dumps(growth_plan)))
            conn.commit()
            
            self.logger.info(f"💾 Growth plan saved: {plan_id}")
            
        except Exception as e:
            self.logger.error(f"Error saving growth plan: {e}")
        finally:
            cursor.close()
    
    # ============================================================================
    # ENHANCED EXISTING METHODS
    # ============================================================================
    
    def analyze_trends(self, industry: str = None) -> Dict:
        """
        Enhanced trend detection using business insights
        """
        # Get base trends from Marketing SEO ChatBot
        result = self.marketing_chatbot.analyze_trends(industry)
        
        # Add real performance trends from business_insights
        performance_trends = self.insights_analyzer.get_page_summary(30)
        
        result['performance_trends'] = {
            'engagement_trend': performance_trends.get('trends', {}).get('engagement_trend', 0),
            'impression_trend': performance_trends.get('trends', {}).get('impression_trend', 0),
            'top_performing_topics': self._extract_top_topics_from_posts()
        }
        
        return result
    
    def _extract_top_topics_from_posts(self, limit: int = 5) -> List[str]:
        """
        Extract common topics from top performing posts
        """
        top_posts = self.insights_analyzer.get_top_performing_posts(limit)
        topics = []
        
        for post in top_posts:
            content = post.get('post_content', '')
            if content and len(content) > 10:
                # Simple topic extraction - can be enhanced with NLP
                words = content.split()[:5]
                topic = ' '.join(words[:3])
                if topic and len(topic) > 5:
                    topics.append(topic)
        
        return topics[:limit]
    
    def suggest_strategy(self, platform: str) -> Dict:
        """
        Enhanced strategy suggestion using real data
        """
        # Get base strategy
        strategy = self.marketing_chatbot.suggest_strategy(platform, "growth")
        
        # Enhance with real insights
        if platform.lower() == "facebook":
            best_times = self.insights_analyzer.get_best_posting_times()
            top_posts = self.insights_analyzer.get_top_performing_posts(3)
            
            strategy['data_driven_insights'] = {
                'best_posting_time': f"{best_times.get('best_hour', 18)}:00 on {best_times.get('best_day', 'Wednesday')}",
                'whats_working': [
                    f"Posts like: {post.get('post_content', '')[:50]}..." 
                    for post in top_posts if post.get('post_content')
                ],
                'recommended_frequency': '5-7 posts per week',
                'content_mix': {
                    'Educational': '40%',
                    'Engagement': '30%',
                    'Inspirational': '20%',
                    'Promotional': '10%'
                }
            }
        
        return strategy
    
    def improve_strategy(self) -> Dict:
        """
        Enhanced strategy improvement based on real performance data
        """
        # Get performance analysis
        analysis = self.analyze_page_growth(30)
        
        # Get AI recommendations based on insights
        try:
            prompt = f"""
            Based on this performance data, provide 5 specific recommendations to improve organic growth:
            
            Summary: {json.dumps(analysis.get('summary', {}), indent=2)}
            Growth Rate: {json.dumps(analysis.get('growth_rate', {}), indent=2)}
            Health Score: {analysis.get('overall_health', {}).get('score', 0)}/100
            
            Return as JSON array of recommendations with priority (high/medium/low) and expected impact.
            """
            
            messages = [
                {"role": "system", "content": "You are a growth strategist. Return ONLY valid JSON array with objects containing 'recommendation', 'priority', and 'expected_impact' fields."},
                {"role": "user", "content": prompt}
            ]
            
            result = self.marketing_groq.get_completion(messages, max_tokens=800, temperature=0.7)
            import re
            json_match = re.search(r'\[.*\]', result, re.DOTALL)
            
            ai_recommendations = json.loads(json_match.group()) if json_match else []
            
        except Exception as e:
            self.logger.error(f"AI recommendation error: {e}")
            ai_recommendations = []
        
        # Combine with data-driven recommendations
        data_recommendations = self.insights_analyzer.get_growth_recommendations()
        
        return {
            'improved_strategies': {
                'facebook': self.suggest_strategy('facebook'),
                'linkedin': self.suggest_strategy('linkedin')
            },
            'ai_recommendations': ai_recommendations,
            'data_driven_recommendations': data_recommendations,
            'performance_summary': analysis.get('summary', {}),
            'growth_plan': self.generate_growth_plan(30)
        }
    
    def get_growth_report(self, days: int = 30) -> str:
        """
        Generate comprehensive growth report with insights
        """
        analysis = self.analyze_page_growth(days)
        
        report = []
        report.append("="*70)
        report.append("📈 ORGANIC GROWTH REPORT - WITH BUSINESS INSIGHTS")
        report.append("="*70)
        report.append(f"Period: Last {days} days")
        report.append(f"Report Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        report.append("")
        
        # Health Score
        health = analysis.get('overall_health', {})
        report.append("🏥 PAGE HEALTH SCORE")
        report.append("-"*40)
        report.append(f"Score: {health.get('score', 0)}/100 - {health.get('status', 'unknown').upper()}")
        report.append(f"Message: {health.get('message', '')}")
        report.append("")
        
        # Performance Summary
        summary = analysis.get('summary', {})
        report.append("📊 PERFORMANCE SUMMARY")
        report.append("-"*40)
        report.append(f"Total Posts: {summary.get('total_posts', 0)}")
        report.append(f"Total Impressions: {summary.get('total_impressions', 0):,}")
        report.append(f"Avg Impressions/Post: {summary.get('avg_impressions_per_post', 0):,.0f}")
        report.append(f"Avg Engagement Rate: {summary.get('avg_engagement_rate', 0)}%")
        report.append(f"Total Reactions: {summary.get('total_reactions', 0):,}")
        report.append(f"Total Clicks: {summary.get('total_clicks', 0):,}")
        report.append("")
        
        # Growth Trends
        growth = analysis.get('growth_rate', {})
        report.append("📈 GROWTH TRENDS")
        report.append("-"*40)
        report.append(f"Weekly Growth: {growth.get('weekly_growth', 0)}%")
        report.append(f"Engagement Growth: {growth.get('engagement_growth', 0)}%")
        report.append(f"Trend Direction: {growth.get('trend', 'stable').upper()}")
        report.append("")
        
        # Best Posting Times
        best_times = analysis.get('best_posting_times', {})
        report.append("⏰ BEST POSTING TIMES")
        report.append("-"*40)
        report.append(f"Optimal Time: {best_times.get('best_hour', 18)}:00 on {best_times.get('best_day', 'Wednesday')}")
        report.append(f"Top 5 Time Slots:")
        for i, time_slot in enumerate(best_times.get('top_times', [])[:5], 1):
            report.append(f"  {i}. {time_slot.get('hour')}:00 on {time_slot.get('day')} ({time_slot.get('engagement', 0)}% engagement)")
        report.append("")
        
        # Top Performing Posts
        top_posts = analysis.get('top_performing_posts', [])[:3]
        if top_posts:
            report.append("🏆 TOP PERFORMING POSTS")
            report.append("-"*40)
            for i, post in enumerate(top_posts, 1):
                report.append(f"{i}. {post.get('post_content', 'No content')[:60]}...")
                report.append(f"   📊 {post.get('engagement_rate', 0):.1f}% engagement | {post.get('impressions', 0):,} impressions")
                report.append("")
        
        # Recommendations
        recommendations = analysis.get('recommendations', [])
        if recommendations:
            report.append("💡 GROWTH RECOMMENDATIONS")
            report.append("-"*40)
            for rec in recommendations[:5]:
                report.append(f"• [{rec.get('priority', 'medium').upper()}] {rec.get('recommendation', '')}")
                for action in rec.get('action_items', [])[:2]:
                    report.append(f"  → {action}")
                report.append("")
        
        report.append("="*70)
        report.append("Next Steps: Use generate_growth_plan() for detailed action plan")
        report.append("="*70)
        
        return "\n".join(report)
    
    def export_insights_to_csv(self, filename: str = None) -> str:
        """
        Export business insights to CSV for external analysis
        
        Args:
            filename: Output filename (optional)
        
        Returns:
            Path to exported file
        """
        import pandas as pd
        import os
        
        conn = self.marketing_db._get_connection()
        if not conn:
            return None
        
        try:
            # Fetch all insights
            df = pd.read_sql("""
                SELECT 
                    post_id,
                    post_content,
                    posted_at,
                    impressions,
                    likes_count,
                    reactions_count,
                    comments_count,
                    shares_count,
                    clicks,
                    CASE 
                        WHEN impressions > 0 THEN (reactions_count + comments_count + shares_count) * 100.0 / impressions
                        ELSE 0 
                    END as engagement_rate,
                    positive_feedback,
                    negative_feedback,
                    captured_at
                FROM business_insights 
                WHERE platform = 'facebook'
                AND post_id NOT LIKE '%page%'
                ORDER BY posted_at DESC
            """, conn)
            
            if filename is None:
                filename = f"facebook_insights_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            
            df.to_csv(filename, index=False, encoding='utf-8-sig')
            self.logger.info(f"📊 Exported {len(df)} insights to {filename}")
            
            return filename
            
        except Exception as e:
            self.logger.error(f"Error exporting insights: {e}")
            return None
        finally:
            conn.close()
    
    def shutdown(self):
        """Clean shutdown of growth engine"""
        if self.marketing_db:
            self.marketing_db.disconnect()
        self.logger.info("✅ Growth Engine v2.0 shutdown complete")


# ============================================================================
# UPDATED INTEGRATION FUNCTION
# ============================================================================

def integrate_growth_engine(brain_hub, db_config, groq_client):
    """
    Integration function for Enhanced Growth Engine with Brain Hub
    """
    try:
        reasoning_engine = getattr(brain_hub, 'reasoning_engine', None)
        
        growth_engine = GrowthEngine(
            db_config=db_config,
            groq_client=groq_client,
            reasoning_engine=reasoning_engine
        )
        
        # Add convenience methods to brain_hub
        brain_hub.growth_engine = growth_engine
        brain_hub.analyze_page_growth = lambda days=30: growth_engine.analyze_page_growth(days)
        brain_hub.generate_growth_plan = lambda days=30: growth_engine.generate_growth_plan(days)
        brain_hub.get_growth_report = lambda days=30: growth_engine.get_growth_report(days)
        brain_hub.export_insights = lambda filename=None: growth_engine.export_insights_to_csv(filename)
        
        logger.info("✅ Enhanced Growth Engine integrated with Brain Hub")
        return growth_engine
        
    except Exception as e:
        logger.error(f"❌ Failed to integrate Growth Engine: {e}")
        traceback.print_exc()
        return None


# ============================================================================
# EXAMPLE USAGE
# ============================================================================

if __name__ == "__main__":
    print("🧪 Testing Enhanced Growth Engine with Business Insights...")
    
    # Mock config
    test_config = {
        'host': 'localhost',
        'user': 'jarvis_user',
        'password': 'jarvis_password123',
        'database': 'jarvis_database',
        'port': 3306
    }
    
    # Mock Groq client
    class MockGroq:
        def __init__(self):
            self.api_key = "mock_key"
        def get_completion(self, messages, max_tokens, temperature):
            return '[{"recommendation": "Increase posting frequency", "priority": "high", "expected_impact": "+30% engagement"}]'
    
    engine = GrowthEngine(test_config, MockGroq())
    
    # Test insights analysis
    print("\n📊 Testing page growth analysis...")
    analysis = engine.analyze_page_growth(30)
    print(f"Page Health: {analysis.get('overall_health', {}).get('score', 0)}/100")
    print(f"Growth Rate: {analysis.get('growth_rate', {}).get('weekly_growth', 0)}%")
    
    # Test growth plan generation
    print("\n📋 Testing growth plan generation...")
    plan = engine.generate_growth_plan(30)
    print(f"Plan: {plan.get('plan_name')}")
    print(f"Priority Recommendations: {len(plan.get('priority_recommendations', []))}")
    
    # Test full report
    print("\n📈 Testing growth report...")
    report = engine.get_growth_report(30)
    print(report[:500] + "...")
    
    print("\n✅ Enhanced Growth Engine test complete!")