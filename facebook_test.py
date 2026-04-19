"""
TEST SCRIPT for Facebook Page Monitor - Continuous Mode Only
Run this to test the monitor with auto insights collection and order tracking
"""

import sys
sys.path.append("D:/python/jervis")

import logging
import time
import threading
from datetime import datetime

logging.basicConfig(level=logging.INFO)

# Import required modules
from backend.confic import MYSQL_CONFIG, GroqAPIKey_for_Business, FACEBOOK_CONFIG
from backend.vision_all.business_intelligence_engine import BusinessIntelligenceEngine
from backend.marketing_agent.business_cognitive_modules import BusinessCognitiveModules
from backend.chatbot_business import BusinessGroqClient
from backend.marketing_agent.facebook_monitor import FacebookPageMonitor
from backend.marketing_agent.bangla_language_engine import BanglaLanguageEngine

# ===== INSIGHTS COLLECTOR THREAD =====
insights_collector_running = False
insights_thread = None

def start_insights_collector(monitor, page_id, account_id, check_interval=3600):
    """Start background thread to collect insights for all posts"""
    global insights_collector_running, insights_thread
    
    def collect_insights():
        global insights_collector_running
        print("   📊 Insights collector started (checking every hour)")
        
        while insights_collector_running:
            try:
                # Get all posts without insights
                conn = monitor.db._get_connection()
                if conn:
                    cursor = conn.cursor(dictionary=True)
                    cursor.execute("""
                        SELECT id, platform_post_id, content, posted_at 
                        FROM business_posts 
                        WHERE platform_post_id IS NOT NULL
                        AND id NOT IN (SELECT DISTINCT post_id FROM business_insights WHERE post_id IS NOT NULL)
                        LIMIT 10
                    """)
                    posts = cursor.fetchall()
                    cursor.close()
                    
                    if posts:
                        print(f"   📊 Found {len(posts)} posts needing insights")
                        
                        for post in posts:
                            print(f"      Fetching insights for post {post['id'][:20]}...")
                            insights = monitor.fetch_post_insights(
                                post['platform_post_id'], 
                                page_id, 
                                account_id
                            )
                            
                            if insights:
                                monitor.save_post_insights(
                                    post_id=post['id'],
                                    post_content=post['content'][:500],
                                    post_type='engagement',
                                    posted_at=post['posted_at'],
                                    insights=insights
                                )
                                print(f"         ✅ Insights saved")
                            else:
                                print(f"         ⚠️ No insights available yet")
                    
                    conn.close()
                
                # Sleep for check_interval
                for _ in range(check_interval):
                    if not insights_collector_running:
                        break
                    time.sleep(1)
                    
            except Exception as e:
                print(f"   ❌ Insights collector error: {e}")
                time.sleep(60)
    
    insights_collector_running = True
    insights_thread = threading.Thread(target=collect_insights, daemon=True)
    insights_thread.start()
    return insights_thread


def stop_insights_collector():
    """Stop the insights collector thread"""
    global insights_collector_running, insights_thread
    insights_collector_running = False
    if insights_thread:
        insights_thread.join(timeout=5)
    print("   📊 Insights collector stopped")


def collect_existing_post_insights(monitor, page_id, account_id, limit=20):
    """
    Fetch and store insights for existing Facebook posts directly
    """
    print("\n" + "="*60)
    print("📊 COLLECTING INSIGHTS FOR EXISTING FACEBOOK POSTS")
    print("="*60)
    
    result = monitor.fetch_and_store_all_post_insights(page_id, account_id, limit)
    
    if result.get('success'):
        print(f"\n✅ Insights Collection Complete!")
        print(f"   📊 Total posts found: {result.get('total_posts', 0)}")
        print(f"   ✅ Successfully stored: {result.get('success_count', 0)}")
        print(f"   ⚠️ Failed/No data: {result.get('fail_count', 0)}")
        
        # Show what was stored
        conn = monitor.db._get_connection()
        if conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("""
                    SELECT post_id, likes_count, impressions, captured_at 
                    FROM business_insights 
                    WHERE platform = 'facebook'
                    ORDER BY captured_at DESC 
                    LIMIT 5
                """)
                recent = cursor.fetchall()
                
                if recent:
                    print(f"\n📈 Recent insights stored:")
                    for r in recent:
                        print(f"   📍 Post: {r['post_id'][:20]}...")
                        print(f"      👍 Likes: {r['likes_count']}, 👁️ Impressions: {r['impressions']}")
                        print(f"      📅 Captured: {r['captured_at']}")
            except Exception as e:
                print(f"   Error fetching recent insights: {e}")
            finally:
                cursor.close()
    else:
        print(f"\n❌ Error collecting insights: {result.get('error', 'Unknown error')}")
    
    return result


def test_facebook_monitor():
    print("\n" + "="*60)
    print("🧪 INITIALIZING FACEBOOK PAGE MONITOR")
    print("="*60 + "\n")
    
    # Step 1: Initialize Business Intelligence Engine
    print("1. Initializing Business Intelligence Engine...")
    business_engine = BusinessIntelligenceEngine(MYSQL_CONFIG)
    print("   ✅ Business Intelligence Engine ready\n")
    
    # Step 2: Connect Facebook account
    print("2. Connecting Facebook account...")
    account_id = business_engine.connect_account(
        platform='facebook',
        credentials={
            'page_id': FACEBOOK_CONFIG['page_id'],
            'access_token': FACEBOOK_CONFIG['access_token'],
            'account_name': FACEBOOK_CONFIG['page_name']
        }
    )
    
    if account_id:
        print(f"   ✅ Facebook page connected! Account ID: {account_id[:8]}...")
    else:
        print("   ❌ Failed to connect Facebook page. Check your access token.")
        return None, None, None, None
    
    # Step 3: Initialize Cognitive Modules
    print("\n3. Initializing Cognitive Modules...")
    groq_client = BusinessGroqClient(GroqAPIKey_for_Business)
    cognitive = BusinessCognitiveModules(MYSQL_CONFIG, groq_client)
    print("   ✅ Cognitive Modules ready\n")
    
    # Step 4: Create Facebook Monitor
    print("4. Creating Facebook Monitor...")
    monitor = FacebookPageMonitor(business_engine, cognitive, business_engine.db)
    
    # Set a simple callback for testing
    def test_callback(message, data):
        print(f"\n📢 [NOTIFICATION]")
        print(f"   Type: {data.get('type')}")
        if data.get('spoken'):
            print(f"   Spoken: {data.get('spoken')}")
        print(f"   Message: {message[:200]}...")
    
    monitor.set_notification_callback(test_callback)
    print("   ✅ Monitor created\n")
    
    return monitor, business_engine, cognitive, account_id


def attach_vision_engine(monitor):
    """Attach vision engine to monitor for product detection"""
    from backend.marketing_agent.enhanced_visual_intelligence import LightweightVisionEngine
    
    print("\n📦 Initializing Vision Engine...")
    vision_engine = LightweightVisionEngine(
        groq_client=None,
        enable_async=False,
        vision_api_key="AIzaSyDk5_cpXwhsuoP8uoTEihOvNg7hyQXRebU",
        db_config=MYSQL_CONFIG
    )
    
    monitor.set_vision_engine(vision_engine)
    print("✅ Vision engine attached to monitor\n")
    return vision_engine


def run_continuous_monitor(interval_seconds: int = 30, duration_minutes: int = 5):
    """
    Run auto-reply test continuously for specified duration with order tracking
    """
    print("\n" + "="*60)
    print("🚀 FACEBOOK PAGE MONITOR - CONTINUOUS MODE")
    print("="*60)
    print(f"   Check interval: {interval_seconds} seconds")
    print(f"   Run duration: {duration_minutes} minutes")
    print("="*60 + "\n")
    
    # Initialize the monitor
    monitor, business_engine, cognitive, account_id = test_facebook_monitor()
    
    if not monitor:
        print("❌ Failed to initialize monitor")
        return
    
    # Get page_id
    accounts = business_engine.get_accounts()
    facebook_accounts = [a for a in accounts if a.get('platform') == 'facebook']
    if not facebook_accounts:
        print("❌ No Facebook account found")
        return
    page_id = facebook_accounts[0].get('credentials', {}).get('page_id')
    
    # ===== COLLECT INSIGHTS FOR EXISTING POSTS FIRST =====
    print("\n" + "="*60)
    print("📊 STEP 1: Collecting insights for existing Facebook posts...")
    print("="*60)
    collect_existing_post_insights(monitor, page_id, account_id, limit=20)
    # =====================================================
    
    # ===== ATTACH VISION ENGINE FOR REAL IMAGE DETECTION =====
    vision_engine = attach_vision_engine(monitor)
    # ========================================================
    
    # ===== START INSIGHTS COLLECTOR =====
    print("\n📊 Starting background insights collector...")
    start_insights_collector(monitor, page_id, account_id, check_interval=3600)
    # ===================================
    
    # Create a stop event for graceful shutdown
    stop_event = threading.Event()
    
    def run_monitor():
        """Run monitor in a loop"""
        iterations = 0
        start_time = time.time()
        max_duration = duration_minutes * 60
        
        while not stop_event.is_set():
            iterations += 1
            print(f"\n{'='*60}")
            print(f"🔁 Iteration #{iterations} at {time.strftime('%H:%M:%S')}")
            print(f"{'='*60}")
            
            try:
                # Check for new comments
                print("\n📝 Checking for new comments...")
                monitor._check_new_comments()
                
                # Check for new messages
                print("\n💬 Checking for new messages...")
                monitor._check_new_messages()
                
                # Check if duration limit reached
                elapsed = time.time() - start_time
                if elapsed >= max_duration:
                    print(f"\n⏰ Duration limit reached ({duration_minutes} minutes)")
                    break
                
                # Wait for next iteration
                remaining = max_duration - elapsed
                print(f"\n⏳ Next check in {interval_seconds} seconds...")
                print(f"   Time remaining: {remaining/60:.1f} minutes")
                
                # Wait with periodic check for stop event
                for _ in range(interval_seconds):
                    if stop_event.is_set():
                        break
                    time.sleep(1)
                    
            except KeyboardInterrupt:
                print("\n🛑 Keyboard interrupt received")
                break
            except Exception as e:
                print(f"\n❌ Error in monitor loop: {e}")
                time.sleep(interval_seconds)
    
    try:
        # Start monitor in a separate thread
        monitor_thread = threading.Thread(target=run_monitor, daemon=True)
        monitor_thread.start()
        
        print("\n" + "="*60)
        print("✅ MONITOR IS RUNNING!")
        print("="*60)
        print("💡 Features Active:")
        print("   📸 Product detection from images")
        print("   💬 Auto-reply to messages")
        print("   📝 Auto-reply to comments")
        print("   🛍️ Order collection (name, phone, address)")
        print("   📊 Insights collection (hourly)")
        print("   🗣️ Bangla/Banglish language support")
        print("\n   Press Ctrl+C to stop\n")
        
        # Keep main thread alive
        while monitor_thread.is_alive():
            monitor_thread.join(1)
            
    except KeyboardInterrupt:
        print("\n\n🛑 Stopping monitor...")
    finally:
        stop_event.set()
        stop_insights_collector()
        monitor.stop()
        if vision_engine:
            vision_engine.shutdown()
        print("\n✅ Monitor stopped successfully!")


# ============================================================================
# MAIN ENTRY POINT - ONLY OPTION 1
# ============================================================================

if __name__ == "__main__":
    print("\n" + "="*60)
    print("📱 FACEBOOK PAGE MONITOR - WITH ORDER TRACKING")
    print("="*60)
    
    # Get user input
    interval = input("\nCheck interval in seconds (default 30): ").strip()
    interval = int(interval) if interval else 30
    
    duration = input("Run duration in minutes (default 5): ").strip()
    duration = int(duration) if duration else 5
    
    # Run the monitor
    run_continuous_monitor(interval_seconds=interval, duration_minutes=duration)