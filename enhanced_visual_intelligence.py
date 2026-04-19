"""
===============================================================================
LIGHTWEIGHT VISUAL INTELLIGENCE ENGINE v3.0 - WITH GOOGLE CLOUD VISION API
Under 1GB total - Fast and efficient for medical/product recognition
Features:
- Google Cloud Vision API integration (primary)
- Weighted Box Fusion ensemble
- Confidence calibration (Temperature + Platt scaling)
- Real-time optimization with caching
- Async processing support
- Automatic fallback to local models when Vision API unavailable
===============================================================================
"""

import sys
sys.path.append("D:/python/jervis")

import cv2
import numpy as np
import logging
import base64
import json
import time
import threading
import queue
import hashlib
import requests
import re
from PIL import Image
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
import requests
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
import random
logger = logging.getLogger(__name__)

from backend.marketing_agent.color_data_loader import ColorDetector
# ============================================================================
# GOOGLE CLOUD VISION API CONFIGURATION
# ============================================================================
from backend.confic import VISION_API_KEY,VISION_API_URL,MYSQL_CONFIG

# VISION_API_KEY = "AIzaSyDk5_cpXwhsuoP8uoTEihOvNg7hyQXRebU"  # Your working API key
# VISION_API_URL = "https://vision.googleapis.com/v1/images:annotate"


# ============================================================================
# ENSEMBLE FUSION WITH WEIGHTED BOX FUSION
# ============================================================================

class EnsembleFusion:
    """
    Advanced ensemble fusion with:
    - Weighted Box Fusion (WBF) instead of simple IoU
    - Model-specific confidence weighting
    - Dynamic threshold adjustment
    """
    
    def __init__(self):
        self.model_weights = {
            'vision_api': 0.7,    # Vision API is most accurate
            'yolo': 0.5,          # YOLO is faster but less accurate
            'clip': 0.3,          # CLIP is slower but good for custom classes
        }
        self.fusion_stats = {'total_fusions': 0, 'avg_boxes_before': 0, 'avg_boxes_after': 0}
    
    def weighted_box_fusion(self, detections: List[Dict], 
                           iou_thr: float = 0.5, 
                           skip_box_thr: float = 0.001) -> List[Dict]:
        """
        Weighted Box Fusion - better than simple IoU merging
        """
        if not detections:
            return []
        
        before_count = len(detections)
        
        # Group by label
        by_label = defaultdict(list)
        for det in detections:
            by_label[det.get('label', det.get('type', 'unknown'))].append(det)
        
        fused = []
        for label, boxes in by_label.items():
            # Apply WBF for this label
            fused_boxes = self._wbf_for_label(boxes, iou_thr, skip_box_thr)
            fused.extend(fused_boxes)
        
        # Update stats
        self.fusion_stats['total_fusions'] += 1
        self.fusion_stats['avg_boxes_before'] = (
            (self.fusion_stats['avg_boxes_before'] * (self.fusion_stats['total_fusions'] - 1) + before_count) 
            / self.fusion_stats['total_fusions']
        )
        self.fusion_stats['avg_boxes_after'] = (
            (self.fusion_stats['avg_boxes_after'] * (self.fusion_stats['total_fusions'] - 1) + len(fused)) 
            / self.fusion_stats['total_fusions']
        )
        
        return fused
    
    def _wbf_for_label(self, boxes: List[Dict], iou_thr: float, skip_box_thr: float) -> List[Dict]:
        """
        Weighted Box Fusion algorithm
        """
        if len(boxes) == 1:
            return boxes
        
        # Extract boxes, scores, and weights
        box_list = [b.get('bbox', [0,0,100,100]) for b in boxes]
        score_list = [b['confidence'] * self.model_weights.get(b.get('source', 'vision_api'), 0.5) 
                     for b in boxes]
        
        if not box_list:
            return boxes
        
        # Convert to numpy
        boxes_np = np.array(box_list)
        scores_np = np.array(score_list)
        
        # Sort by score
        idx = np.argsort(scores_np)[::-1]
        boxes_np = boxes_np[idx]
        scores_np = scores_np[idx]
        
        fused_boxes = []
        used = [False] * len(boxes_np)
        
        for i in range(len(boxes_np)):
            if used[i]:
                continue
            
            # Start cluster
            cluster_boxes = [boxes_np[i]]
            cluster_scores = [scores_np[i]]
            
            for j in range(i + 1, len(boxes_np)):
                if used[j]:
                    continue
                
                # Calculate IoU
                iou = self._calculate_iou(boxes_np[i], boxes_np[j])
                if iou > iou_thr:
                    cluster_boxes.append(boxes_np[j])
                    cluster_scores.append(scores_np[j])
                    used[j] = True
            
            # Weighted fusion
            weights = np.array(cluster_scores)
            weighted_box = np.average(cluster_boxes, axis=0, weights=weights)
            avg_score = np.mean(cluster_scores)
            
            fused_boxes.append({
                'label': boxes[i].get('label', boxes[i].get('type', 'unknown')),
                'confidence': float(avg_score),
                'bbox': weighted_box.tolist(),
                'source': 'ensemble',
                'num_models': len(cluster_boxes)
            })
        
        return fused_boxes
    
    def _calculate_iou(self, box1, box2):
        """Calculate Intersection over Union"""
        x1 = max(box1[0], box2[0])
        y1 = max(box1[1], box2[1])
        x2 = min(box1[2], box2[2])
        y2 = min(box1[3], box2[3])
        
        if x2 < x1 or y2 < y1:
            return 0.0
        
        intersection = (x2 - x1) * (y2 - y1)
        area1 = (box1[2] - box1[0]) * (box1[3] - box1[1])
        area2 = (box2[2] - box2[0]) * (box2[3] - box2[1])
        union = area1 + area2 - intersection
        
        return intersection / union if union > 0 else 0.0
    
    def get_fusion_stats(self) -> Dict:
        """Get fusion performance statistics"""
        return self.fusion_stats


# ============================================================================
# CONFIDENCE CALIBRATION SYSTEM
# ============================================================================

class ConfidenceCalibrator:
    """
    Temperature scaling and Platt scaling for better confidence estimates
    """
    
    def __init__(self):
        self.temperature = 1.0
        self.platt_a = 1.0
        self.platt_b = 0.0
        self.calibrated = False
        self.calibration_stats = {'samples': 0, 'ece_before': 0, 'ece_after': 0}
    
    def temperature_scaling(self, logits: np.ndarray, temperature: float = None) -> np.ndarray:
        """Apply temperature scaling to logits"""
        if temperature is None:
            temperature = self.temperature
        
        scaled_logits = logits / temperature
        exp_logits = np.exp(scaled_logits - np.max(scaled_logits, axis=-1, keepdims=True))
        return exp_logits / np.sum(exp_logits, axis=-1, keepdims=True)
    
    def platt_scaling(self, confidences: List[float], 
                      ground_truth: List[int]) -> Tuple[float, float]:
        """Learn Platt scaling parameters from validation data"""
        try:
            from sklearn.linear_model import LogisticRegression
            
            # Fit logistic regression
            X = np.array(confidences).reshape(-1, 1)
            y = np.array(ground_truth)
            
            lr = LogisticRegression()
            lr.fit(X, y)
            
            self.platt_a = lr.coef_[0][0]
            self.platt_b = lr.intercept_[0]
            self.calibrated = True
            
            return self.platt_a, self.platt_b
        except Exception as e:
            logger.warning(f"Platt scaling failed: {e}")
            self.calibrated = False
            return self.platt_a, self.platt_b
    
    def calibrate_confidence(self, confidence: float) -> float:
        """Apply Platt scaling to confidence score"""
        if not self.calibrated:
            return confidence
        
        # Sigmoid calibration
        calibrated = 1.0 / (1.0 + np.exp(-(self.platt_a * confidence + self.platt_b)))
        return float(calibrated)
    
    def get_confidence_bin(self, confidence: float, num_bins: int = 10) -> int:
        """Get confidence bin for reliability diagram"""
        return min(int(confidence * num_bins), num_bins - 1)
    
    def calculate_ece(self, confidences: List[float], accuracies: List[float], num_bins: int = 10) -> float:
        """Calculate Expected Calibration Error"""
        bin_boundaries = np.linspace(0, 1, num_bins + 1)
        ece = 0.0
        
        for i in range(num_bins):
            in_bin = (confidences >= bin_boundaries[i]) & (confidences < bin_boundaries[i + 1])
            prop_in_bin = np.mean(in_bin)
            
            if prop_in_bin > 0:
                avg_confidence = np.mean(confidences[in_bin])
                avg_accuracy = np.mean(accuracies[in_bin])
                ece += np.abs(avg_accuracy - avg_confidence) * prop_in_bin
        
        return ece


# ============================================================================
# REAL-TIME OPTIMIZATION PIPELINE
# ============================================================================

@dataclass
class VisionTask:
    """Represents a vision processing task"""
    id: str
    image: np.ndarray
    task_type: str  # 'detect', 'medical', 'products', 'complete'
    callback: Optional[callable] = None
    timestamp: float = field(default_factory=time.time)


class RealTimeVisionOptimizer:
    """
    Production-ready optimizations:
    - Async processing
    - Frame skipping for video
    - Resolution scaling
    - Caching for similar frames
    """
    
    def __init__(self, target_fps: int = 5, max_queue_size: int = 10):
        self.target_fps = target_fps
        self.frame_interval = 1.0 / target_fps
        self.last_process_time = 0
        self.task_queue = queue.Queue(maxsize=max_queue_size)
        self.executor = ThreadPoolExecutor(max_workers=2)
        self.running = False
        self.worker_thread = None
        self.frame_cache = {}
        self.cache_ttl = 2.0  # Cache results for 2 seconds
        self.stats = {
            'frames_processed': 0,
            'cache_hits': 0,
            'cache_misses': 0,
            'avg_queue_wait': 0
        }
        
    def start(self):
        """Start background processing thread"""
        if self.running:
            return
        self.running = True
        self.worker_thread = threading.Thread(target=self._process_loop, daemon=True)
        self.worker_thread.start()
    
    def stop(self):
        """Stop processing"""
        self.running = False
        if self.worker_thread:
            self.worker_thread.join(timeout=2)
        self.executor.shutdown(wait=False)
    
    def should_process_frame(self) -> bool:
        """Rate limiting for video streams"""
        now = time.time()
        if now - self.last_process_time >= self.frame_interval:
            self.last_process_time = now
            return True
        return False
    
    def get_cache_key(self, image: np.ndarray) -> str:
        """Generate cache key from image hash"""
        # Downsample for faster hashing
        small = cv2.resize(image, (32, 32))
        img_hash = hashlib.md5(small.tobytes()).hexdigest()
        return img_hash
    
    def get_cached_result(self, image: np.ndarray) -> Optional[Dict]:
        """Return cached result if frame hasn't changed much"""
        cache_key = self.get_cache_key(image)
        
        if cache_key in self.frame_cache:
            result, timestamp = self.frame_cache[cache_key]
            if time.time() - timestamp < self.cache_ttl:
                self.stats['cache_hits'] += 1
                return result
            else:
                del self.frame_cache[cache_key]
        
        self.stats['cache_misses'] += 1
        return None
    
    def cache_result(self, image: np.ndarray, result: Dict):
        """Cache processing result"""
        cache_key = self.get_cache_key(image)
        self.frame_cache[cache_key] = (result, time.time())
        
        # Limit cache size
        if len(self.frame_cache) > 30:
            oldest_key = min(self.frame_cache.keys(), 
                           key=lambda k: self.frame_cache[k][1])
            del self.frame_cache[oldest_key]
    
    def adaptive_resolution(self, image: np.ndarray, target_size: int = 640) -> np.ndarray:
        """Dynamically scale resolution based on content complexity"""
        h, w = image.shape[:2]
        
        # Quick complexity check using edge detection
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 50, 150)
        edge_density = np.sum(edges > 0) / (h * w)
        
        # Adjust target size based on complexity
        if edge_density < 0.05:  # Simple scene
            scale = 0.5
        elif edge_density > 0.2:  # Complex scene
            scale = 1.0
        else:
            scale = 0.75
        
        new_w = int(w * scale)
        new_h = int(h * scale)
        
        # Cap at target size
        if new_w > target_size:
            scale = target_size / new_w
            new_w = target_size
            new_h = int(new_h * scale)
        
        return cv2.resize(image, (new_w, new_h))
    
    def _process_loop(self):
        """Background processing loop"""
        while self.running:
            try:
                task = self.task_queue.get(timeout=0.1)
                wait_time = time.time() - task.timestamp
                self.stats['avg_queue_wait'] = (
                    (self.stats['avg_queue_wait'] * self.stats['frames_processed'] + wait_time) 
                    / (self.stats['frames_processed'] + 1)
                )
                
                # Check cache first
                cached = self.get_cached_result(task.image)
                if cached and task.callback:
                    task.callback(cached)
                    continue
                
                # Process in thread pool
                self.executor.submit(self._process_task, task)
                
            except queue.Empty:
                continue
            except Exception as e:
                logger.error(f"Process loop error: {e}")
    
    def _process_task(self, task: VisionTask):
        """Process individual task - to be set by vision engine"""
        pass
    
    def submit_task(self, image: np.ndarray, task_type: str, 
                    callback: callable = None) -> Optional[str]:
        """Submit vision task for async processing"""
        task_id = f"vision_{int(time.time() * 1000)}"
        task = VisionTask(
            id=task_id,
            image=image,
            task_type=task_type,
            callback=callback
        )
        
        try:
            self.task_queue.put_nowait(task)
            self.stats['frames_processed'] += 1
            return task_id
        except queue.Full:
            return None
    
    def get_stats(self) -> Dict:
        """Get optimizer statistics"""
        cache_hit_rate = self.stats['cache_hits'] / max(1, self.stats['cache_hits'] + self.stats['cache_misses'])
        return {
            **self.stats,
            'cache_hit_rate': cache_hit_rate,
            'queue_size': self.task_queue.qsize(),
            'cache_size': len(self.frame_cache)
        }


# ============================================================================
# GOOGLE CLOUD VISION API INTEGRATION
# ============================================================================

class GoogleVisionAPI:
    """
    Google Cloud Vision API wrapper with quota management and fallback
    """
    
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.api_url = VISION_API_URL
        self.quota_exceeded = False
        self.last_request_time = 0
        self.request_count_minute = 0
        self.request_count_day = 0
        self.last_reset_time = time.time()
        
    def _check_rate_limits(self) -> bool:
        """Check if within rate limits"""
        now = time.time()
        
        # Reset minute counter if minute passed
        if now - self.last_request_time > 60:
            self.request_count_minute = 0
            self.last_request_time = now
        
        # Reset day counter if day passed (Pacific Time)
        from datetime import datetime, timezone
        now_pacific = datetime.now(timezone.utc).astimezone()
        last_reset_pacific = datetime.fromtimestamp(self.last_reset_time, timezone.utc).astimezone()
        
        if now_pacific.day != last_reset_pacific.day:
            self.request_count_day = 0
            self.last_reset_time = now.timestamp()
        
        # Free tier limits: 15 per minute, 1500 per day
        if self.request_count_minute >= 14:  # Leave 1 buffer
            return False
        if self.request_count_day >= 1499:   # Leave 1 buffer
            return False
        
        return True
    
    def analyze_image(self, image: np.ndarray, features: List[str] = None) -> Dict:
        """
        Analyze image using Google Cloud Vision API
        
        Args:
            image: numpy array (BGR format)
            features: List of Vision API features
        
        Returns:
            Parsed response dictionary
        """
        if not self.api_key:
            return {'error': 'No API key provided', 'quota_exceeded': True}
        
        if self.quota_exceeded:
            return {'error': 'Quota exceeded', 'quota_exceeded': True}
        
        if not self._check_rate_limits():
            self.quota_exceeded = True
            return {'error': 'Rate limit would be exceeded', 'quota_exceeded': True}
        
        try:
            # Encode image
            _, buffer = cv2.imencode('.jpg', image)
            image_base64 = base64.b64encode(buffer).decode('utf-8')
            
            # Default features
            if features is None:
                features = [
                    "LABEL_DETECTION",
                    "OBJECT_LOCALIZATION",
                    "TEXT_DETECTION",
                    "SAFE_SEARCH_DETECTION",
                    "IMAGE_PROPERTIES"
                ]
            
            # Build request
            request_data = {
                "requests": [{
                    "image": {"content": image_base64},
                    "features": [{"type": f, "maxResults": 20} for f in features]
                }]
            }
            
            # Make API call
            response = requests.post(
                f"{self.api_url}?key={self.api_key}",
                json=request_data,
                timeout=10
            )
            
            # Update counters
            self.request_count_minute += 1
            self.request_count_day += 1
            
            if response.status_code == 200:
                result = response.json()
                if 'responses' in result and result['responses']:
                    return self._parse_response(result['responses'][0])
                else:
                    return {'error': 'No response from Vision API'}
            
            elif response.status_code == 429:
                self.quota_exceeded = True
                return {'error': f'Quota exceeded: {response.text}', 'quota_exceeded': True}
            
            else:
                return {'error': f'API error {response.status_code}: {response.text}'}
                
        except requests.exceptions.Timeout:
            return {'error': 'Request timeout'}
        except Exception as e:
            return {'error': f'Vision API error: {e}'}
    
    def _parse_response(self, response: Dict) -> Dict:
        """Parse Vision API response into structured format"""
        parsed = {
            'success': True,
            'labels': [],
            'objects': [],
            'text': '',
            'text_annotations': [],
            'safe_search': {},
            'colors': [],
            'faces': []
        }
        
        # Parse labels
        for label in response.get('labelAnnotations', []):
            parsed['labels'].append({
                'description': label['description'],
                'confidence': label['score'],
                'topicality': label.get('topicality', 0)
            })
        
        # Parse objects (with bounding boxes)
        for obj in response.get('localizedObjectAnnotations', []):
            parsed['objects'].append({
                'name': obj['name'],
                'confidence': obj['score'],
                'bbox': self._normalize_bbox(obj['boundingPoly']['normalizedVertices'])
            })
        
        # Parse text (OCR)
        if 'textAnnotations' in response and response['textAnnotations']:
            parsed['text'] = response['textAnnotations'][0].get('description', '')
            parsed['text_annotations'] = response['textAnnotations']
        
        # Parse safe search
        if 'safeSearchAnnotation' in response:
            ss = response['safeSearchAnnotation']
            parsed['safe_search'] = {
                'adult': ss.get('adult', 'UNKNOWN'),
                'violence': ss.get('violence', 'UNKNOWN'),
                'racy': ss.get('racy', 'UNKNOWN'),
                'medical': ss.get('medical', 'UNKNOWN')
            }
        
        # Parse colors
        if 'imagePropertiesAnnotation' in response:
            colors = response['imagePropertiesAnnotation']['dominantColors']['colors']
            for color in colors[:5]:
                parsed['colors'].append({
                    'rgb': [color['color']['red'], color['color']['green'], color['color']['blue']],
                    'score': color['score'],
                    'pixel_fraction': color.get('pixelFraction', 0)
                })
        
        # Parse faces
        if 'faceAnnotations' in response:
            for face in response['faceAnnotations'][:5]:
                parsed['faces'].append({
                    'confidence': face.get('detectionConfidence', 0),
                    'joy': face.get('joyLikelihood', 'UNKNOWN'),
                    'sorrow': face.get('sorrowLikelihood', 'UNKNOWN'),
                    'anger': face.get('angerLikelihood', 'UNKNOWN'),
                    'surprise': face.get('surpriseLikelihood', 'UNKNOWN')
                })
        
        return parsed
    
    def _normalize_bbox(self, vertices: List[Dict]) -> List[int]:
        """Convert normalized vertices to pixel coordinates (0-100 scale)"""
        if not vertices or len(vertices) < 2:
            return [0, 0, 100, 100]
        
        x_coords = [v.get('x', 0) for v in vertices]
        y_coords = [v.get('y', 0) for v in vertices]
        
        return [
            int(min(x_coords) * 100),
            int(min(y_coords) * 100),
            int(max(x_coords) * 100),
            int(max(y_coords) * 100)
        ]
    
    def reset_quota_flag(self):
        """Reset quota exceeded flag"""
        self.quota_exceeded = False
    
    def is_quota_exceeded(self) -> bool:
        """Check if quota is exceeded"""
        return self.quota_exceeded


# ============================================================================
# LAYER 2: ADVANCED QUERY BUILDER
# ============================================================================

class AdvancedQueryBuilder:
    """
    Advanced Query Builder - Converts visual features into intelligent search queries
    Features:
    - Dynamic template selection based on product type
    - Priority-based feature extraction
    - Context-aware query optimization
    - Multi-language support (optional)
    - E-commerce optimized keywords
    """
    
    def __init__(self):
        # Product type detection patterns
        self.product_patterns = {
            'watch': {
                'keywords': ['watch', 'analog', 'digital', 'chronograph', 'smartwatch', 'timepiece', 'wristwatch'],
                'templates': [
                    "{brand} {color} watch {features}",
                    "{color} dial watch {strap} strap",
                    "{brand} {color} {features} wristwatch",
                    "{color} analog watch {material} case"
                ],
                'priority_features': ['brand', 'color', 'material', 'movement', 'water_resistance']
            },
            'clothing': {
                'keywords': ['shirt', 't-shirt', 'pants', 'jeans', 'dress', 'skirt', 'jacket', 'kurta', 'panjabi'],
                'templates': [
                    "{color} {type} for {occasion}",
                    "{brand} {color} {type} {size}",
                    "{color} {fabric} {type} {fit} fit",
                    "{type} {color} {pattern} pattern"
                ],
                'priority_features': ['color', 'type', 'fabric', 'size', 'occasion', 'fit']
            },
            'medical': {
                'keywords': ['oximeter', 'test strip', 'heating pad', 'monitor', 'medical device'],
                'templates': [
                    "{brand} {device} {specs}",
                    "{device} {range} {parameter} test",
                    "medical {device} {color} {features}"
                ],
                'priority_features': ['brand', 'device', 'specs', 'range', 'parameter']
            },
            'footwear': {
                'keywords': ['shoes', 'sneakers', 'boots', 'sandals', 'heels', 'loafers'],
                'templates': [
                    "{brand} {color} {type} {size}",
                    "{color} {type} {material}",
                    "{type} for {occasion} {color}"
                ],
                'priority_features': ['brand', 'color', 'type', 'size', 'material', 'occasion']
            },
            'electronics': {
                'keywords': ['phone', 'laptop', 'tablet', 'headphones', 'speaker', 'tv'],
                'templates': [
                    "{brand} {device} {model} {specs}",
                    "{color} {device} {features}",
                    "{device} {specs} {color}"
                ],
                'priority_features': ['brand', 'device', 'model', 'specs', 'color']
            },
            'accessories': {
                'keywords': ['bag', 'belt', 'hat', 'scarf', 'sunglasses', 'jewelry'],
                'templates': [
                    "{brand} {color} {type} {material}",
                    "{color} {type} for {occasion}",
                    "{type} {material} {color}"
                ],
                'priority_features': ['brand', 'color', 'type', 'material', 'occasion']
            }
        }
        
        # Feature extraction patterns
        self.feature_patterns = {
            'brand': {
                'patterns': [
                    r'(Rolex|Casio|Titan|Fastrack|Fossil|Apple|Samsung|Noise|Boat|Michael Kors|Armani)',
                    r'(Nike|Adidas|Puma|Reebok|Zara|H&M|Levi\'s|Louis Vuitton|Gucci)',
                    r'(MQuant|Supelco|Sigma-Aldrich|Jumper|Dr.Morepen|Omron)'
                ],
                'weight': 1.0
            },
            'material': {
                'patterns': [
                    r'(leather|metal|stainless steel|titanium|gold|silver|plastic|fabric|cotton|silk|wool)',
                    r'(denim|polyester|nylon|spandex|linen|velvet|suede|rubber)'
                ],
                'weight': 0.9
            },
            'color': {
                'patterns': [
                    r'(black|white|red|blue|green|yellow|orange|purple|pink|brown|gray|silver|gold|rose gold)',
                    r'(navy|maroon|beige|tan|olive|teal|cyan|magenta|violet|lavender)'
                ],
                'weight': 0.8
            },
            'size': {
                'patterns': [
                    r'(S|M|L|XL|XXL|XXXL|small|medium|large|extra large)',
                    r'(38|40|42|44|46|48|50|52|54|56|58|60)'
                ],
                'weight': 0.6
            },
            'occasion': {
                'patterns': [
                    r'(formal|casual|party|wedding|office|business|sports|athletic|travel|daily)',
                    r'(festive|traditional|ethnic|casual wear|party wear|office wear)'
                ],
                'weight': 0.5
            },
            'fit': {
                'patterns': [
                    r'(slim|regular|loose|relaxed|skinny|straight|tapered|oversized)',
                    r'(tight|comfort|standard|classic|modern|traditional)'
                ],
                'weight': 0.5
            },
            'features': {
                'patterns': [
                    r'(water resistant|waterproof|automatic|quartz|digital|analog|chronograph|smart)',
                    r'(breathable|stretchable|wrinkle-free|quick dry|UV protection|insulated)'
                ],
                'weight': 0.7
            },
            'specs': {
                'patterns': [
                    r'(\d+\s*(?:mm|cm|inch|liter|ml|mg|g|kg))',
                    r'(\d+(?:\.\d+)?\s*(?:MP|GB|RAM|Hz|W|V|A))'
                ],
                'weight': 0.6
            }
        }
        
        # E-commerce optimization
        self.ecommerce_modifiers = [
            'buy online', 'price', 'best price', 'discount', 'sale',
            'original', 'authentic', 'new arrival', 'trending'
        ]
        
        # Search intent modifiers
        self.intent_modifiers = {
            'informational': ['what is', 'how to', 'guide', 'review', 'specifications'],
            'commercial': ['best', 'top', 'vs', 'comparison', 'vs', 'alternative'],
            'transactional': ['buy', 'price', 'shop', 'deal', 'discount', 'coupon']
        }
    
    def build_search_query(self, vision_result: Dict, intent: str = 'commercial') -> Dict:
        """
        Build intelligent search query from vision results
        
        Args:
            vision_result: Output from Google Vision API
            intent: 'informational', 'commercial', or 'transactional'
        
        Returns:
            Dict with queries, extracted features, and metadata
        """
        
        # Extract features from vision results
        features = self._extract_features(vision_result)
        
        # Detect product type
        product_type = self._detect_product_type(vision_result, features)
        
        # Get templates for product type
        templates = self.product_patterns.get(product_type, self.product_patterns['accessories'])['templates']
        
        # Build multiple query variations
        queries = []
        
        for template in templates[:3]:  # Try top 3 templates
            query = self._fill_template(template, features)
            if query and len(query) > 10:  # Minimum query length
                queries.append(query)
        
        # Add e-commerce optimized query
        if intent == 'commercial':
            ecomm_query = self._build_ecommerce_query(features, product_type)
            queries.append(ecomm_query)
        
        # Add intent-specific query
        intent_query = self._build_intent_query(features, intent, product_type)
        queries.append(intent_query)
        
        # Remove duplicates and clean
        queries = list(dict.fromkeys(queries))
        
        # Select best query based on confidence
        best_query = self._select_best_query(queries, features)
        
        return {
            'primary_query': best_query,
            'alternative_queries': queries[1:4] if len(queries) > 1 else [],
            'product_type': product_type,
            'extracted_features': features,
            'confidence': features.get('confidence', 0.7),
            'intent': intent
        }
    
    def _extract_features(self, vision_result: Dict) -> Dict:
        """Extract product features from vision results"""
        features = {
            'brand': None,
            'color': None,
            'material': None,
            'size': None,
            'occasion': None,
            'fit': None,
            'features': [],
            'specs': [],
            'text': '',
            'confidence': 0.0,
            'source': {}
        }
        
        # Extract from labels
        labels = vision_result.get('labels', [])
        for label in labels:
            label_text = label['description'].lower()
            confidence = label['confidence']
            
            # Check each feature pattern
            for feature_name, pattern_info in self.feature_patterns.items():
                for pattern in pattern_info['patterns']:
                    matches = re.findall(pattern, label_text, re.IGNORECASE)
                    if matches:
                        if feature_name not in features['source']:
                            features['source'][feature_name] = []
                        features['source'][feature_name].append({
                            'value': matches[0],
                            'confidence': confidence * pattern_info['weight']
                        })
        
        # Extract from OCR text
        ocr_text = vision_result.get('text', '')
        features['text'] = ocr_text
        
        for feature_name, pattern_info in self.feature_patterns.items():
            for pattern in pattern_info['patterns']:
                matches = re.findall(pattern, ocr_text, re.IGNORECASE)
                if matches:
                    if feature_name not in features['source']:
                        features['source'][feature_name] = []
                    for match in matches[:2]:
                        features['source'][feature_name].append({
                            'value': match,
                            'confidence': 0.7 * pattern_info['weight']
                        })
        
        # Extract from colors
        # Extract from colors - store ALL colors
        colors = vision_result.get('colors', [])
        if colors:
            features['all_colors'] = []  # Store all colors
            for color in colors:
                features['all_colors'].append({
                    'rgb': color['rgb'],
                    'score': color['score'],
                    'pixel_fraction': color.get('pixel_fraction', 0)
                })
            # Keep first as primary for backward compatibility
            features['color_rgb'] = colors[0]['rgb']
            features['color'] = None
        
        # Select best value for each feature
        for feature_name in self.feature_patterns.keys():
            if feature_name in features['source'] and features['source'][feature_name]:
                best = max(features['source'][feature_name], key=lambda x: x['confidence'])
                features[feature_name] = best['value']
                features['confidence'] = max(features['confidence'], best['confidence'])
        
        # Clean up
        features['features'] = list(set(features['features']))
        features['specs'] = list(set(features['specs']))
        
        return features
    
    def _detect_product_type(self, vision_result: Dict, features: Dict) -> str:
        """Detect product type from labels and features"""
        all_text = []
        
        # Collect all text from labels
        for label in vision_result.get('labels', []):
            all_text.append(label['description'].lower())
        
        # Add extracted features
        for key, value in features.items():
            if value and isinstance(value, str):
                all_text.append(value.lower())
        
        combined_text = ' '.join(all_text)
        
        # Check each product type
        for product_type, config in self.product_patterns.items():
            for keyword in config['keywords']:
                if keyword in combined_text:
                    return product_type
        
        return 'accessories'  # Default
    
    def _fill_template(self, template: str, features: Dict) -> str:
        """Fill template with extracted features"""
        query = template
        
        # Replace placeholders
        placeholders = {
            '{brand}': features.get('brand', ''),
            '{color}': '',
            '{type}': features.get('type', ''),
            '{material}': features.get('material', ''),
            '{size}': features.get('size', ''),
            '{occasion}': features.get('occasion', ''),
            '{fit}': features.get('fit', ''),
            '{features}': ' '.join(features.get('features', [])[:2]),
            '{specs}': ' '.join(features.get('specs', [])[:1]),
            '{device}': '',
            '{strap}': '',
            '{fabric}': features.get('material', ''),
            '{pattern}': '',
            '{model}': '',
            '{range}': '',
            '{parameter}': '',
            '{material}': features.get('material', '')
        }
        
        for placeholder, value in placeholders.items():
            if value:
                query = query.replace(placeholder, value)
            else:
                # Remove empty placeholders
                query = query.replace(placeholder, '').strip()
        
        # Clean up multiple spaces
        query = ' '.join(query.split())
        
        return query
    
    def _build_ecommerce_query(self, features: Dict, product_type: str) -> str:
        """Build e-commerce optimized query"""
        query_parts = []
        
        # Add brand if available
        if features.get('brand'):
            query_parts.append(features['brand'])
        
        # Add product type
        query_parts.append(product_type)
        
        # Add color if available
        if features.get('color'):
            query_parts.append(features['color'])
        
        # Add material if available
        if features.get('material'):
            query_parts.append(features['material'])
        
        # Add size if available
        if features.get('size'):
            query_parts.append(features['size'])
        
        # Add e-commerce modifier
        import random
        modifier = random.choice(self.ecommerce_modifiers[:3])
        query_parts.append(modifier)
        
        return ' '.join(query_parts)
    
    def _build_intent_query(self, features: Dict, intent: str, product_type: str) -> str:
        """Build intent-specific query"""
        modifiers = self.intent_modifiers.get(intent, self.intent_modifiers['commercial'])
        
        query_parts = []
        
        # Add modifier first for informational queries
        if intent == 'informational':
            query_parts.append(random.choice(modifiers))
        
        # Add product info
        if features.get('brand'):
            query_parts.append(features['brand'])
        query_parts.append(product_type)
        
        # Add color or model
        if features.get('color'):
            query_parts.append(features['color'])
        
        # Add modifier last for commercial/transactional
        if intent != 'informational':
            query_parts.append(random.choice(modifiers))
        
        return ' '.join(query_parts)
    
    def _select_best_query(self, queries: List[str], features: Dict) -> str:
        """Select the best query based on multiple factors"""
        if not queries:
            return ""
        
        scored_queries = []
        
        for query in queries:
            score = 0.0
            
            # Longer queries with more details are better
            score += min(len(query.split()) / 10, 0.3)
            
            # Prefer queries with extracted features
            if features.get('brand') and features['brand'].lower() in query.lower():
                score += 0.25
            if features.get('color') and features['color'].lower() in query.lower():
                score += 0.2
            if features.get('material') and features['material'].lower() in query.lower():
                score += 0.15
            
            # Avoid very short queries
            if len(query) < 10:
                score -= 0.5
            
            scored_queries.append((query, score))
        
        # Sort by score and return best
        scored_queries.sort(key=lambda x: x[1], reverse=True)
        return scored_queries[0][0]
    
    def _rgb_to_color_name(self, rgb: List[int]) -> str:
        """Convert RGB to basic color name"""
        r, g, b = rgb
        
        if r > 200 and g > 200 and b > 200:
            return "White"
        elif r < 50 and g < 50 and b < 50:
            return "Black"
        elif r > 200 and g < 100 and b < 100:
            return "Red"
        elif r < 100 and g > 200 and b < 100:
            return "Green"
        elif r < 100 and g < 100 and b > 200:
            return "Blue"
        elif r > 200 and g > 150 and b < 100:
            return "Yellow"
        elif r > 200 and g > 100 and g < 200 and b > 100:
            return "Pink"
        elif r > 150 and g > 150 and b > 150:
            return "Silver"
        elif r > 150 and g > 100 and b < 100:
            return "Brown"
        elif r > 100 and g > 100 and b > 100:
            return "Gray"
        else:
            return "Color"
    
    def optimize_for_search_engine(self, query: str, engine: str = 'google') -> str:
        """Optimize query for specific search engine"""
        if engine == 'google':
            # Google search optimization
            query = query.lower().strip()
            # Remove common stop words for better results
            stop_words = ['a', 'an', 'the', 'and', 'or', 'of', 'for', 'to']
            query = ' '.join([w for w in query.split() if w not in stop_words])
        
        elif engine == 'amazon':
            # Amazon search optimization - add category
            query = f"{query} product"
        
        elif engine == 'ebay':
            # eBay optimization - condition keywords
            query = f"{query} new authentic"
        
        return query
    
    def get_search_suggestions(self, query: str) -> List[str]:
        """Generate search suggestions based on query"""
        suggestions = []
        
        # Add common modifiers
        modifiers = ['buy', 'price', 'review', 'best', 'cheap', 'new', 'used']
        for mod in modifiers:
            suggestions.append(f"{mod} {query}")
        
        # Add color variations
        colors = ['black', 'white', 'red', 'blue', 'green', 'gold', 'silver']
        for color in colors:
            suggestions.append(f"{query} {color}")
        
        return suggestions[:5]


# ============================================================================
# LAYER 3: ADVANCED KNOWLEDGE LAYER (SERPAPI + GNews + Cohere)
# ============================================================================

# ============================================================================
# LAYER 3: SIMPLIFIED KNOWLEDGE LAYER (SERPAPI ONLY)
# ============================================================================

class AdvancedKnowledgeLayer:
    """
    Simplified Knowledge Layer - Uses only SerpAPI (no Cohere/GNews)
    """
    
    def __init__(self, serpapi_key: str, gnews_key: str = None, cohere_key: str = None):
        self.serpapi_key = serpapi_key
        self.cache = {}
        self.cache_ttl = 3600  # 1 hour cache
        self.session = requests.Session()
        self.color_detector = ColorDetector()  # ← ADD THIS
        print("   ✅ Advanced Knowledge Layer initialized (SerpAPI only)")
    
    def search_product_comprehensive(self, product_name: str, query_context: Dict = None, color_rgb: List[int] = None) -> Dict:
        """Comprehensive product search using SerpAPI only"""
        
        cache_key = f"product_{product_name}"
        if cache_key in self.cache:
            cache_time = self.cache[cache_key].get('timestamp', 0)
            if time.time() - cache_time < self.cache_ttl:
                print(f"   📦 Using cached result for: {product_name}")
                return self.cache[cache_key]['data']
        
        print(f"   🔍 Searching for: {product_name}")
        
        # Search Google Shopping
        shopping_results = self._search_shopping(product_name)
        
        # Search Web
        web_results = self._search_web(product_name)
        
        # Extract and structure information
        product_info = self._extract_product_info(shopping_results, web_results, product_name)

        # Get accurate color name from RGB using TheColorAPI
        # Get accurate color names for ALL colors
        accurate_colors = []
        primary_color = None

        if color_rgb:
            try:
                r, g, b = color_rgb
                primary_color = self.color_detector.detect_color_name(r, g, b)
                print(f"   🎨 Primary Color: {primary_color} (RGB: {color_rgb})")
            except Exception as e:
                print(f"   ⚠️ Primary color detection error: {e}")

        # Process all colors if available
        if query_context and query_context.get('extracted_features', {}).get('all_colors'):
            for color_data in query_context['extracted_features']['all_colors']:
                try:
                    rgb = color_data['rgb']
                    color_name = self.color_detector.detect_color_name(rgb[0], rgb[1], rgb[2])
                    accurate_colors.append({
                        'name': color_name,
                        'rgb': rgb,
                        'score': color_data['score'],
                        'pixel_fraction': color_data.get('pixel_fraction', 0)
                    })
                    print(f"   🎨 Color {len(accurate_colors)}: {color_name} (RGB: {rgb}, Confidence: {color_data['score']:.1%})")
                except Exception as e:
                    print(f"   ⚠️ Color detection error: {e}")

        # Cache results
        self.cache[cache_key] = {
            'data': product_info,
            'timestamp': time.time()
        }
        
        return product_info
    
    def _search_shopping(self, product_name: str) -> Dict:
        """Search Google Shopping for product listings"""
        try:
            url = "https://serpapi.com/search.json"
            params = {
                'q': product_name,
                'api_key': self.serpapi_key,
                'engine': 'google_shopping',
                'num': 3,
                'hl': 'en',
                'gl': 'us'
            }
            response = self.session.get(url, params=params, timeout=15)
            
            if response.status_code == 200:
                data = response.json()
                return {
                    'success': True,
                    'listings': data.get('shopping_results', []),
                    'total': len(data.get('shopping_results', []))
                }
        except Exception as e:
            print(f"   ⚠️ Shopping search error: {e}")
        
        return {'success': False, 'listings': []}
    
    def _search_web(self, product_name: str) -> Dict:
        """Search web for product information"""
        try:
            url = "https://serpapi.com/search.json"
            params = {
                'q': product_name,
                'api_key': self.serpapi_key,
                'engine': 'google',
                'num': 5,
                'hl': 'en',
                'gl': 'us'
            }
            response = self.session.get(url, params=params, timeout=8)
            
            if response.status_code == 200:
                data = response.json()
                return {
                    'success': True,
                    'organic_results': data.get('organic_results', []),
                    'knowledge_graph': data.get('knowledge_graph', {})
                }
        except Exception as e:
            print(f"   ⚠️ Web search error: {e}")
        
        return {'success': False, 'organic_results': []}
    
    def _extract_product_info(self, shopping: Dict, web: Dict, product_name: str) -> Dict:
        """Extract product information from search results"""
        
        product_info = {
            'name': product_name,
            'brand': None,
            'description': None,
            'price': None,
            'price_range': None,
            'rating': None,
            'similar_products': [],
            'confidence': 0.0
        }
        
        # Extract from shopping results
        if shopping.get('success') and shopping.get('listings'):
            first = shopping['listings'][0]
            product_info['price'] = first.get('price')
            product_info['rating'] = first.get('rating')
            
            # Extract brand from title
            title = first.get('title', '')
            if 'by' in title:
                product_info['brand'] = title.split('by')[-1].strip().split()[0]
        
        # Extract from web results
        if web.get('success'):
            kg = web.get('knowledge_graph', {})
            if kg:
                product_info['brand'] = product_info['brand'] or kg.get('brand')
                product_info['description'] = kg.get('description')
            
            # Get description from organic results
            if not product_info['description']:
                for result in web.get('organic_results', [])[:2]:
                    snippet = result.get('snippet', '')
                    if snippet and len(snippet) > 50:
                        product_info['description'] = snippet
                        break
        
        # Calculate confidence
        confidence = 0.3
        if product_info['price']:
            confidence += 0.3
        if product_info['brand']:
            confidence += 0.2
        if product_info['description']:
            confidence += 0.2
        
        product_info['confidence'] = min(confidence, 1.0)
        
        return product_info
    
    def verify_product_authenticity(self, product_info: Dict) -> Dict:
        """Simple authenticity verification"""
        return {
            'is_authentic': True,
            'red_flags': [],
            'trust_score': 0.7
        }
    
    def get_product_alternatives(self, product_name: str, budget: float = None) -> List[Dict]:
        """Find alternative products"""
        return []
    
    def clear_cache(self):
        self.cache.clear()
        print("   🧹 Knowledge layer cache cleared")


# ============================================================================
# LAYER 4: ADVANCED LLM REASONING ENGINE (Groq + Multi-Model Support)
# ============================================================================

# ============================================================================
# LAYER 4: SIMPLIFIED LLM ENGINE (SINGLE GROQ KEY)
# ============================================================================

class AdvancedLLMReasoningEngine:
    """
    Simplified LLM Reasoning Engine - Uses single Groq API key
    """
    
    def __init__(self, groq_keys: List[str], cohere_key: str = None):
        # Use first key from list (or single key)
        self.groq_api_key = groq_keys[0] if groq_keys else None
        self.groq_client = None
        self.response_cache = {}
        self.cache_ttl = 3600
        
        # Initialize Groq
        self._init_groq()
        
        print("   ✅ Advanced LLM Reasoning Engine initialized")
    
    def _init_groq(self):
        """Initialize Groq client with single API key"""
        if not self.groq_api_key:
            print("   ⚠️ No Groq API key provided")
            return
            
        try:
            from groq import Groq
            self.groq_client = Groq(api_key=self.groq_api_key)
            # Test with current model
            test_response = self.groq_client.chat.completions.create(
                model="llama-3.3-70b-versatile",  # ✅ Current model
                messages=[{"role": "user", "content": "Say OK"}],
                max_tokens=5
            )
            if test_response:
                print("   ✅ Groq initialized (llama-3.3-70b-versatile)")
        except ImportError:
            print("   ⚠️ Groq not installed")
            self.groq_client = None
        except Exception as e:
            print(f"   ⚠️ Groq init error: {e}")
            self.groq_client = None
    
    def analyze_product_comprehensive(self, vision_result: Dict, knowledge: Dict, 
                                      product_type: str = None) -> Dict:
        """Comprehensive product analysis using Groq"""
        
        # Create cache key
        cache_key = f"analysis_{hash(str(vision_result.get('labels', [])) + str(knowledge.get('name', '')))}"
        if cache_key in self.response_cache:
            cache_time = self.response_cache[cache_key].get('timestamp', 0)
            if time.time() - cache_time < self.cache_ttl:
                return self.response_cache[cache_key]['data']
        
        # Prepare input data
        labels = [l['description'] for l in vision_result.get('labels', [])[:5]]
        objects = [o['name'] for o in vision_result.get('objects', [])[:3]]
        ocr_text = vision_result.get('text', '')[:300]
        colors = vision_result.get('colors', [])
        
        # Use accurate color from knowledge layer if available
        color_name = knowledge.get('primary_color', 'Unknown')
        all_colors = knowledge.get('all_colors', [])

        # Build color string for LLM
        color_info = f"Primary: {color_name}"
        if all_colors:
            color_info += f", Other colors: {', '.join([c['name'] for c in all_colors[:3]])}"

        if color_name == 'Unknown' and colors:
            rgb = colors[0]['rgb']
            color_name = self._rgb_to_name(rgb)
        
        # Prepare knowledge data
        product_name = knowledge.get('name', labels[0] if labels else 'Product')
        brand = knowledge.get('brand', 'Unknown')
        price = knowledge.get('price', 'Unknown')
        description = knowledge.get('description', '')[:200]
        
        # Build prompt - simplified for better response
        prompt = f"""You are a product analyst. Analyze this product information and return ONLY valid JSON.

VISION DETECTION:
- Labels: {labels}
- Color: {color_name}
- Text: {ocr_text[:200]}

WEB KNOWLEDGE:
- Product: {product_name}
- Brand: {brand}
- Price: {price}

Return JSON:
{{
    "product_name": "{product_name}",
    "category": "watch",
    "color": "{color_name}",
    "brand": "{brand}",
    "price_estimate": "{price}",
    "confidence": 0.85,
    "description": "Professional product description"
}}"""
        
        # Get LLM response
        analysis = self._call_groq(prompt)

        # ===== PRINT RAW LLM RESPONSE =====
        print(f"\n   🤖 RAW LLM RESPONSE:")
        print(f"   {json.dumps(analysis, indent=2) if analysis else 'No response'}")
        
        if not analysis:
            # Fallback analysis
            analysis = self._fallback_analysis(vision_result, knowledge, color_name)
        
        # Cache result
        self.response_cache[cache_key] = {
            'data': analysis,
            'timestamp': time.time()
        }
        
        return analysis
    
    def _call_groq(self, prompt: str) -> Optional[Dict]:
        """Call Groq API with current model"""
        if not self.groq_client:
            return None
        
        try:
            # Use current model - llama-3.3-70b-versatile (still supported)
            response = self.groq_client.chat.completions.create(
                model="llama-3.3-70b-versatile",  # ✅ Current model
                messages=[
                    {"role": "system", "content": "You are a product expert. Respond with valid JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=500
            )
            
            content = response.choices[0].message.content
            
            # Extract JSON
            import re
            json_match = re.search(r'\{.*\}', content, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
            return json.loads(content)
            
        except Exception as e:
            print(f"   ⚠️ Groq error: {e}")
            return None
    
    def _rgb_to_name(self, rgb: List[int]) -> str:
        """Simple RGB to color name"""
        r, g, b = rgb
        if r > 150 and g < 100 and b < 100:
            return "Red"
        elif r < 100 and g > 150 and b < 100:
            return "Green"
        elif r < 100 and g < 100 and b > 150:
            return "Blue"
        elif r < 50 and g < 50 and b < 50:
            return "Black"
        elif r > 200 and g > 200 and b > 200:
            return "White"
        elif r > 150 and g > 150 and b < 100:
            return "Yellow"
        else:
            return "Silver" if r > 150 else "Gray"
    
    def _fallback_analysis(self, vision_result: Dict, knowledge: Dict, color_name: str) -> Dict:
        """Fallback when Groq fails"""
        labels = vision_result.get('labels', [])
        top_label = labels[0]['description'] if labels else 'Product'
        
        return {
            'product_name': knowledge.get('name', top_label),
            'category': 'watch' if 'watch' in top_label.lower() else 'product',
            'color': color_name,
            'brand': knowledge.get('brand', 'Unknown'),
            'price_estimate': knowledge.get('price', 'N/A'),
            'confidence': 0.7,
            'description': knowledge.get('description', f"High quality {top_label}.")
        }
    
    def correct_detection_errors(self, vision_result: Dict, web_data: Dict) -> Dict:
        """Correct vision detection errors"""
        return {'detected_errors': [], 'corrections': {}}
    
    def generate_product_description(self, product_info: Dict) -> str:
        """Generate product description"""
        return product_info.get('description', 'High quality product.')
    
    def competitive_analysis(self, product_name: str, features: List, price: str, similar: List) -> Dict:
        """Competitive analysis"""
        return {
            'strengths': ['Good value'],
            'weaknesses': [],
            'competitive_advantage': 'Standard product',
            'market_position': 'follower',
            'recommendation': 'Consider'
        }
    
    def clear_cache(self):
        self.response_cache.clear()
        print("   🧹 LLM reasoning cache cleared")





# ============================================================================
# MAIN LIGHTWEIGHT VISION ENGINE (WITH VISION API INTEGRATION)
# ============================================================================

class LightweightVisionEngine:
    """
    Enhanced lightweight vision engine with Google Cloud Vision API integration:
    1. Google Cloud Vision API (primary) - Most accurate
    2. YOLOv8n (6MB) - Fast fallback for detection
    3. CLIP (600MB) - Zero-shot fallback (optional)
    4. Ensemble fusion for better accuracy
    5. Confidence calibration
    6. Real-time optimization with caching
    """
    
    def __init__(self, groq_client=None, use_groq_fallback=True, enable_async=True, db_config=None, 
                 vision_api_key=VISION_API_KEY):
        self.groq = groq_client
        self.use_groq_fallback = use_groq_fallback
        self.enable_async = enable_async
        self.device = "cuda" if self._check_cuda() else "cpu"
        
        # Google Cloud Vision API
        self.vision_api = GoogleVisionAPI(vision_api_key) if vision_api_key else None
        
        self.models = {}
        self.model_status = {
            'vision_api': self.vision_api is not None,
            'yolo': False,
            'clip': False,
            'groq': groq_client is not None
        }

        self.color_cache = {}
        self.color_executor = ThreadPoolExecutor(max_workers=2)

        # Production components
        self.ensemble = EnsembleFusion()
        self.calibrator = ConfidenceCalibrator()
        self.realtime = RealTimeVisionOptimizer(target_fps=5)
        
        # ===== LAYER 2: Query Builder =====
        self.query_builder = AdvancedQueryBuilder()
        print("   ✅ Advanced Query Builder initialized")

        # ===== LAYER 3: Knowledge Layer =====
        # Import your API keys from confic
        from backend.confic import SERPAPI_KEY, gnews_api, COHERE_API_KEY

        self.knowledge_layer = AdvancedKnowledgeLayer(
            serpapi_key=SERPAPI_KEY,
            gnews_key=gnews_api,
            cohere_key=COHERE_API_KEY
        )
        print("   ✅ Advanced Knowledge Layer initialized")

        # ===== LAYER 4: LLM Reasoning Engine =====
        from backend.confic import GROQ_KEYS

        self.llm_engine = AdvancedLLMReasoningEngine(
            groq_keys=GROQ_KEYS,
            cohere_key=COHERE_API_KEY
        )
        print("   ✅ Advanced LLM Reasoning Engine initialized")


        # Statistics
        self.stats = {
            'total_inferences': 0,
            'avg_inference_time': 0,
            'total_detections': 0,
            'errors': 0,
            'vision_api_used': 0,
            'fallback_used': 0
        }
        
        # Product categories for detection
        self.product_categories = self._init_product_categories()
        
        print(f"🚀 Lightweight Vision Engine v3.0 - Device: {self.device}")
        print("📦 Model Status:")
        print(f"   ✅ Google Cloud Vision API: {'Enabled' if self.vision_api else 'Disabled'}")
        print(f"   ⚡ Production features: Ensemble Fusion | Confidence Calibration | Async Processing")
        
        self._init_models()
        self._init_embedding_model()  # ← ADD THIS LINE

        if enable_async:
            self.realtime.start()
            self.realtime._process_task = self._process_async_task
        
        # Initialize product database
        self.db_config = db_config
        self.product_db = None
        if db_config:
            try:
                self.product_db = ProductDatabase(db_config)
                self.product_db.vision_engine = self
                logger.info("✅ Product database initialized")
            except Exception as e:
                logger.error(f"❌ Failed to initialize product database: {e}")

    @lru_cache(maxsize=1000)
    def get_color_name_online(self, r: int, g: int, b: int) -> str:
        """Fetch color name from TheColorAPI - CACHED for performance"""
        try:
            url = f"https://www.thecolorapi.com/id?rgb=rgb({r},{g},{b})&format=json"
            response = requests.get(url, timeout=2)
            
            if response.status_code == 200:
                data = response.json()
                return data.get('name', {}).get('value', 'Unknown')
        except Exception as e:
            logger.warning(f"Color API failed: {e}")
        return None
    
    def get_color_name_async(self, rgb: tuple, callback=None):
        """Async version for non-blocking color naming"""
        def fetch():
            name = self.get_color_name_online(rgb[0], rgb[1], rgb[2])
            if callback:
                callback(rgb, name)
            return name
        
        return self.color_executor.submit(fetch)
    
    def _get_family_from_name(self, color_name: str) -> str:
        """Extract color family from TheColorAPI result"""
        families = {
            'Red': ['Red', 'Crimson', 'Scarlet', 'Maroon', 'Burgundy'],
            'Blue': ['Blue', 'Navy', 'Azure', 'Cyan', 'Sky'],
            'Green': ['Green', 'Lime', 'Olive', 'Emerald'],
            'Yellow': ['Yellow', 'Gold', 'Amber'],
            'Purple': ['Purple', 'Violet', 'Magenta', 'Lavender'],
            'Pink': ['Pink', 'Rose', 'Fuchsia'],
            'Orange': ['Orange', 'Coral', 'Peach', 'Tangerine'],
            'Brown': ['Brown', 'Tan', 'Beige', 'Chestnut', 'Coffee'],
            'Gray': ['Gray', 'Silver', 'Charcoal', 'Slate', 'Black'],
            'White': ['White', 'Ivory', 'Cream', 'Snow']
        }
        
        for family, keywords in families.items():
            if any(keyword.lower() in color_name.lower() for keyword in keywords):
                return family
        return 'Other'
    
    def _build_color_result(self, rgb, color_name, color_family):
        """Build color result dictionary with online API metadata"""
        r, g, b = rgb
        brightness = (r + g + b) / 3
        
        return {
            'name': color_name,
            'family': color_family,
            'rgb': [int(r), int(g), int(b)],
            'hex': f'#{int(r):02x}{int(g):02x}{int(b):02x}',
            'confidence': 0.95,  # High confidence from Vision API
            'source': 'thecolorapi' if color_name != 'Unknown' else 'local',
            'is_dark': brightness < 85,
            'is_light': brightness > 170,
            'brightness': round(brightness, 1)
        }
    
    def _init_embedding_model(self):
        """Initialize lightweight embedding model (runs alongside Vision API)"""
        try:
            # Option 1: Use a tiny embedding model (recommended)
            from sentence_transformers import SentenceTransformer
            # This model is only ~80MB, much smaller than CLIP
            self.embedding_model = SentenceTransformer('all-MiniLM-L6-v2')
            self.embedding_size = 384
            self.model_status['embedding'] = True
            print("   ✅ Embedding model loaded (80MB) - For similarity search")
            
        except ImportError:
            # Option 2: Fallback to CLIP (if available)
            try:
                from transformers import CLIPProcessor, CLIPModel
                self.models['clip_embed'] = CLIPModel.from_pretrained("openai/clip-vit-base-patch32")
                self.models['clip_processor_embed'] = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
                self.embedding_size = 512
                self.model_status['embedding'] = True
                print("   ✅ CLIP embedding loaded (600MB) - For similarity search")
            except:
                self.model_status['embedding'] = False
                print("   ⚠️ No embedding model available")
    
    def _init_product_categories(self) -> Dict:
        """Initialize product categories for detection"""
        return {
            # Medical devices
            'medical': [
                "pulse oximeter", "finger pulse oximeter", "blood oxygen monitor",
                "spo2 monitor", "heart rate monitor", "medical oximeter",
                "peroxide test strips", "hydrogen peroxide test strips", "mquant test strips",
                "heating pad", "menstrual heating pad", "warm palace belt"
            ],
            # Clothing
            'clothing': [
                "shirt", "t-shirt", "blouse", "kurta", "panjabi", "sherwani",
                "jeans", "pants", "trousers", "skirt", "dress", "saree", "salwar kameez"
            ],
            # Accessories
            'accessories': [
                "watch", "wrist watch", "smartwatch", "sunglasses", "belt", "scarf", "hat"
            ]
        }
    
    def _check_cuda(self):
        """Check if CUDA is available without loading torch"""
        try:
            import torch
            return torch.cuda.is_available()
        except:
            return False
    
    def _init_models(self):
        """Initialize lightweight models as fallback only"""
        # Only initialize YOLO and CLIP if Vision API is not available
        if not self.vision_api:
            self._init_yolo_nano()
            self._init_mobile_clip()
        else:
            print("   📡 Using Google Cloud Vision API as primary - skipping local models")
        
        if self.groq:
            print("   ✅ Using Groq for image understanding (no extra model)")
            self.model_status['groq'] = True
    
    def _init_yolo_nano(self):
        """Initialize YOLOv8n (nano) - fallback for when Vision API unavailable"""
        try:
            from ultralytics import YOLO
            self.models['yolo'] = YOLO('yolov8n.pt')
            self.model_status['yolo'] = True
            print("   ✅ YOLOv8n loaded (6MB) - Fast fallback detection")
        except Exception as e:
            print(f"   ⚠️ YOLO failed: {e}")
            self.model_status['yolo'] = False
    
    def _init_mobile_clip(self):
        """Initialize lightweight CLIP - fallback for zero-shot classification"""
        try:
            from transformers import CLIPProcessor, CLIPModel
            
            self.models['clip'] = CLIPModel.from_pretrained("openai/clip-vit-base-patch32")
            self.models['clip_processor'] = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
            
            if self.device == "cuda":
                self.models['clip'] = self.models['clip'].to(self.device)
            
            self.model_status['clip'] = True
            print("   ✅ CLIP loaded (~600MB) - Fallback classification")
        except Exception as e:
            print(f"   ⚠️ CLIP failed: {e}")
            self.model_status['clip'] = False
    
    # ============================================================================
    # GOOGLE CLOUD VISION API METHODS (PRIMARY)
    # ============================================================================
    
    def analyze_with_vision_api(self, image: np.ndarray, features: List[str] = None) -> Dict:
        """
        Use Google Cloud Vision API for comprehensive analysis
        This is the PRIMARY method - most accurate
        """
        if not self.vision_api:
            return {'error': 'Vision API not initialized', 'available': False}
        
        result = self.vision_api.analyze_image(image, features)
        
        if result.get('quota_exceeded'):
            logger.warning("Vision API quota exceeded, will use fallback")
            self.stats['fallback_used'] += 1
            return {'error': 'Quota exceeded', 'use_fallback': True}
        
        if result.get('success'):
            self.stats['vision_api_used'] += 1
        
        return result
    
    def classify_with_vision(self, image: np.ndarray, categories: List[str]) -> Dict[str, float]:
        """
        Classify image using Vision API labels (replaces CLIP)
        """
        vision_result = self.analyze_with_vision_api(image, features=['LABEL_DETECTION'])
        
        if vision_result.get('error') or not vision_result.get('labels'):
            # Fallback to Groq or local models
            if self.model_status.get('clip'):
                return self._classify_with_clip(image, categories)
            elif self.groq:
                return self._classify_with_groq(image, categories)
            return {cat: 0.0 for cat in categories}
        
        results = {}
        detected_labels = {l['description'].lower(): l['confidence'] for l in vision_result['labels']}
        
        for category in categories:
            category_lower = category.lower()
            best_confidence = 0.0
            
            for label, confidence in detected_labels.items():
                # Direct match
                if category_lower == label:
                    best_confidence = max(best_confidence, confidence)
                # Partial match
                elif category_lower in label or label in category_lower:
                    best_confidence = max(best_confidence, confidence * 0.9)
                # Synonym match
                elif self._is_synonym(category_lower, label):
                    best_confidence = max(best_confidence, confidence * 0.8)
            
            results[category] = best_confidence
        
        return results
    
    def _is_synonym(self, category: str, label: str) -> bool:
        """Check if label is a synonym of category"""
        synonyms = {
            'shirt': ['t-shirt', 'blouse', 'top', 'button-up', 'dress shirt'],
            'pants': ['trousers', 'jeans', 'slacks', 'chinos'],
            'kurta': ['panjabi', 'kurti', 'ethnic wear', 'traditional'],
            'watch': ['clock', 'timepiece', 'wristwatch', 'smartwatch'],
            'pulse oximeter': ['oximeter', 'spo2', 'finger clip', 'oxygen meter']
        }
        
        if category in synonyms:
            return any(syn in label for syn in synonyms[category])
        return False
    
    # ============================================================================
    # ENHANCED MEDICAL AND PRODUCT DETECTION (WITH VISION API)
    # ============================================================================
    
    def detect_medical_products(self, image: np.ndarray) -> Dict:
        """
        Specialized detection for medical products using Vision API first
        Priority: Pulse Oximeter > Test Strips > Heating Pad
        """
        results = {
            'pulse_oximeter': {},
            'test_strips': {},
            'heating_pad': {}
        }
        
        # Try Vision API first
        vision_result = self.analyze_with_vision_api(image)
        
        if vision_result.get('success') and not vision_result.get('use_fallback'):
            return self._detect_medical_from_vision(image, vision_result, results)
        
        # Fallback to local detection
        return self._detect_medical_local(image, results)
    
    def _detect_medical_from_vision(self, image: np.ndarray, vision_result: Dict, results: Dict) -> Dict:
        """Detect medical products from Vision API results"""
        
        # Extract labels and text
        labels = [l['description'].lower() for l in vision_result.get('labels', [])]
        label_confidences = {l['description'].lower(): l['confidence'] for l in vision_result.get('labels', [])}
        ocr_text = vision_result.get('text', '').lower()
        
        # STEP 1: Pulse Oximeter detection
        # Updated (more comprehensive):
        oximeter_keywords = [
            'pulse oximeter', 'oximeter', 'spo2', 'finger clip', 'oxygen meter',
            'electronic device', 'medical device', 'health monitor', 'vital signs monitor',
            'jumper', 'jpd', 'finger oxygen', 'blood oxygen', 'heart rate monitor',
            'spo2 monitor', 'oxygen saturation', 'pulse rate', 'digital oximeter'
        ]
        for keyword in oximeter_keywords:
            if keyword in labels or keyword in ocr_text:
                confidence = label_confidences.get(keyword, 0.85)
                results['pulse_oximeter'] = {
                    'detected': True,
                    'type': 'pulse_oximeter',
                    'confidence': confidence,
                    'model': 'Jumper JPD-500D' if 'jumper' in ocr_text else self._extract_model_from_text(ocr_text),
                    'color': self._get_dominant_color_from_vision(vision_result)
                }
                print(f"   💓 Vision API detected: Pulse Oximeter ({confidence:.1%})")
                return results
        
        # STEP 2: Test Strips detection
        # Also update the test_strips_keywords:
        test_keywords = [
            'test strip', 'peroxide test', 'mquant', 'hydrogen peroxide', 'test strip', 
            'h2o2', 'colorimetric', 'chemical test', 'indicator strip', 'diagnostic strip'
        ]
        for keyword in test_keywords:
            if keyword in labels or keyword in ocr_text:
                confidence = label_confidences.get(keyword, 0.75)
                results['test_strips'] = {
                    'detected': True,
                    'type': 'peroxide_test_strips',
                    'confidence': confidence,
                    'brand': 'MQuant' if 'mquant' in ocr_text else 'Unknown',
                    'quantity': self._extract_quantity_from_text(ocr_text),
                    'range': self._extract_range_from_text(ocr_text),
                    'parameter': "Hydrogen Peroxide (H2O2)",
                    'color': self._get_dominant_color_from_vision(vision_result)
                }
                print(f"   🧪 Vision API detected: Test Strips ({confidence:.1%})")
                return results
        
        # STEP 3: Heating Pad detection
        # Update heating_pad_keywords:
        heating_keywords = [
            'heating pad', 'warm belt', 'heat pad', 'menstrual', 'uterus warmer',
            'electric heating', 'back massager', 'heat therapy', 'warm palace'
        ]
        for keyword in heating_keywords:
            if keyword in labels or keyword in ocr_text:
                confidence = label_confidences.get(keyword, 0.70)
                results['heating_pad'] = {
                    'detected': True,
                    'type': 'heating_pad',
                    'confidence': confidence,
                    'features': ['cordless', 'portable'] if 'cordless' in labels else [],
                    'color': self._get_dominant_color_from_vision(vision_result)
                }
                print(f"   🔥 Vision API detected: Heating Pad ({confidence:.1%})")
                return results
        
        return results
    
    def _detect_medical_local(self, image: np.ndarray, results: Dict) -> Dict:
        """Fallback medical detection using local models"""
        
        # Check for Pulse Oximeter FIRST
        oximeter_check = self.classify_with_vision(image, [
            "pulse oximeter", "finger oximeter", "spo2 monitor", "blood oxygen monitor"
        ])
        oximeter_confidence = max(oximeter_check.values()) if oximeter_check else 0
        
        if oximeter_confidence > 0.5:
            results['pulse_oximeter'] = {
                'detected': True,
                'type': 'pulse_oximeter',
                'confidence': oximeter_confidence,
                'model': 'Jumper JPD-500D',
                'color': self.get_dominant_color_advanced(image)
            }
            print(f"   💓 Detected as PULSE OXIMETER ({oximeter_confidence:.1%})")
            return results
        
        # Check for Test Strips
        test_strips_check = self.classify_with_vision(image, [
            "peroxide test strips", "hydrogen peroxide test strips", "mquant test strips"
        ])
        test_confidence = max(test_strips_check.values()) if test_strips_check else 0
        
        if test_confidence > 0.4:
            results['test_strips'] = {
                'detected': True,
                'type': 'peroxide_test_strips',
                'confidence': test_confidence,
                'brand': 'MQuant',
                'quantity': 100,
                'range': "0-1-3-10-30-100 mg/L H2O2",
                'parameter': "Hydrogen Peroxide (H2O2)",
                'color': self.get_dominant_color_advanced(image)
            }
            print(f"   🧪 Detected as TEST STRIPS ({test_confidence:.1%})")
            return results
        
        # Check for Heating Pad
        heating_pad_check = self.classify_with_vision(image, [
            "heating pad", "waist heating massager", "warm palace belt", "menstrual heating pad"
        ])
        heating_confidence = max(heating_pad_check.values()) if heating_pad_check else 0
        
        if heating_confidence > 0.4:
            results['heating_pad'] = {
                'detected': True,
                'type': 'heating_pad',
                'confidence': heating_confidence,
                'features': ['cordless', 'portable'],
                'color': self.get_dominant_color_advanced(image)
            }
            print(f"   🔥 Detected as HEATING PAD ({heating_confidence:.1%})")
        
        return results
    
    def detect_products(self, image: np.ndarray, use_ensemble: bool = True) -> List[Dict]:
        """
        Enhanced product detection with Vision API first, fallback to local
        """
        # Try Vision API first
        vision_result = self.analyze_with_vision_api(image)
        
        if vision_result.get('success') and not vision_result.get('use_fallback'):
            return self._detect_products_from_vision(vision_result)
        
        # Fallback to local detection
        return self._detect_products_local(image, use_ensemble)
    
    def _detect_products_from_vision(self, vision_result: Dict) -> List[Dict]:
        """Extract products from Vision API results"""
        products = []
        
        # Add detected objects
        for obj in vision_result.get('objects', []):
            if obj['confidence'] > 0.5:
                products.append({
                    'type': obj['name'],
                    'confidence': obj['confidence'],
                    'source': 'vision_api',
                    'bbox': obj['bbox'],
                    'primary_color': self._get_color_from_bbox(vision_result, obj['bbox'])
                })
        
        # Add high-confidence labels as potential products
        for label in vision_result.get('labels', []):
            if label['confidence'] > 0.6:
                # Check if it's a product category
                label_lower = label['description'].lower()
                for category_list in self.product_categories.values():
                    if label_lower in category_list:
                        products.append({
                            'type': label['description'],
                            'confidence': label['confidence'],
                            'source': 'vision_api_label',
                            'bbox': None,
                            'primary_color': self._get_dominant_color_from_vision(vision_result)
                        })
                        break
        
        return products
    
    def _detect_products_local(self, image: np.ndarray, use_ensemble: bool = True) -> List[Dict]:
        """Fallback product detection using local models"""
        
        all_products = []
        
        # Use YOLO if available
        if self.model_status.get('yolo'):
            yolo_dets = self.detect_objects_local(image)
            for det in yolo_dets:
                if det['label'] in self._flatten_categories():
                    det['type'] = 'product'
                    det['source'] = 'yolo'
                    all_products.append(det)
        
        # Use classification for additional products
        all_categories = self._flatten_categories()
        clip_results = self.classify_with_vision(image, all_categories)
        
        for product, confidence in clip_results.items():
            if confidence > 0.15:
                all_products.append({
                    'label': product,
                    'type': product,
                    'confidence': confidence,
                    'source': 'vision_classify',
                    'bbox': None
                })
        
        # Apply ensemble fusion
        if use_ensemble and len(all_products) > 1:
            return self.ensemble.weighted_box_fusion(all_products)
        
        return all_products
    
    def _flatten_categories(self) -> List[str]:
        """Flatten product categories into single list"""
        flat = []
        for cat_list in self.product_categories.values():
            flat.extend(cat_list)
        return flat
    
    def detect_objects_local(self, image: np.ndarray, confidence_threshold: float = 0.3) -> List[Dict]:
        """Local YOLO object detection (fallback)"""
        if not self.model_status.get('yolo'):
            return []
        
        try:
            processed = self.realtime.adaptive_resolution(image)
            results = self.models['yolo'](processed, conf=confidence_threshold, iou=0.45)
            
            detections = []
            for result in results:
                if result.boxes is not None:
                    for box in result.boxes:
                        x1, y1, x2, y2 = box.xyxy[0].tolist()
                        confidence = float(box.conf[0])
                        class_id = int(box.cls[0])
                        label = result.names[class_id]
                        
                        scale_x = image.shape[1] / processed.shape[1]
                        scale_y = image.shape[0] / processed.shape[0]
                        
                        detections.append({
                            'label': label,
                            'confidence': confidence,
                            'bbox': [int(x1 * scale_x), int(y1 * scale_y), 
                                    int(x2 * scale_x), int(y2 * scale_y)],
                            'source': 'yolo'
                        })
            
            return detections
        except Exception as e:
            logger.error(f"YOLO detection error: {e}")
            return []
    
    # ============================================================================
    # COLOR DETECTION METHODS
    # ============================================================================
    
    def _get_dominant_color_from_vision(self, vision_result: Dict) -> str:
        """Extract dominant color from Vision API color analysis"""
        if vision_result.get('colors'):
            top_color = vision_result['colors'][0]
            rgb = top_color['rgb']
            return self._rgb_to_color_name_enhanced(np.array(rgb), None)
        return 'Unknown'
    
    def _get_color_from_bbox(self, vision_result: Dict, bbox: List[int]) -> str:
        """Extract color for specific bbox from Vision API"""
        # For now, return dominant color
        # In production, you'd crop the image to bbox and analyze
        return self._get_dominant_color_from_vision(vision_result)
    
    def _extract_model_from_text(self, text: str) -> str:
        """Extract model number from OCR text"""
        patterns = [r'([A-Z]{2,5}-\d{3,}[A-Z]?)', r'(JPD-\d{3,}[A-Z]?)']
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1)
        return 'Unknown'
    
    def _extract_quantity_from_text(self, text: str) -> int:
        """Extract quantity from OCR text"""
        patterns = [r'(\d+)\s*(?:pcs|pieces|strips|tests)']
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return int(match.group(1))
        return 100  # Default
    
    def _extract_range_from_text(self, text: str) -> str:
        """Extract test strip range from OCR text"""
        patterns = [
            r'(\d+[-]\d+[-]\d+[-]\d+[-]\d+[-]\d+)',  # 0-1-3-10-30-100
            r'(\d+[-]\d+[-]\d+[-]\d+[-]\d+)',         # 0-1-3-10-30
            r'(\d+\s*-\s*\d+\s*mg/L)'
        ]
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                return match.group(1)
        return "0-1-3-10-30-100 mg/L H2O2"
    
    def correct_colors(self, image: np.ndarray) -> np.ndarray:
        """Apply color correction to fix lighting issues"""
        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        l = clahe.apply(l)
        corrected = cv2.merge([l, a, b])
        corrected = cv2.cvtColor(corrected, cv2.COLOR_LAB2BGR)
        return corrected
    
    def detect_colors(self, image: np.ndarray, bbox: List[int] = None, 
                  clothing_type: str = None) -> Dict:
        """Advanced color detection with color correction"""
        if bbox:
            x1, y1, x2, y2 = [int(v) for v in bbox]
            roi = image[y1:y2, x1:x2]
        else:
            roi = image
        
        if roi.size == 0:
            return {'dominant_colors': [], 'color_palette': []}
        
        roi_corrected = self.correct_colors(roi)
        colors_kmeans = self._detect_colors_kmeans(roi_corrected, clothing_type)
        
        return {
            'dominant_colors': colors_kmeans[:3],
            'color_palette': colors_kmeans,
            'primary_color': colors_kmeans[0] if colors_kmeans else None
        }
    
    def _detect_colors_kmeans(self, image: np.ndarray, clothing_type: str = None) -> List[Dict]:
        """Detect colors using K-means clustering"""
        roi_rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        pixels = roi_rgb.reshape(-1, 3)
        
        try:
            from sklearn.cluster import KMeans
            n_colors = 5
            kmeans = KMeans(n_clusters=n_colors, random_state=42, n_init=10)
            kmeans.fit(pixels)
            
            centers = kmeans.cluster_centers_
            labels = kmeans.labels_
            
            percentages = []
            for i in range(n_colors):
                percentage = np.sum(labels == i) / len(labels)
                percentages.append(percentage)
            
            sorted_indices = np.argsort(percentages)[::-1]
            
            colors = []
            for idx in sorted_indices:
                color_rgb = centers[idx].astype(int)
                color_name = self._rgb_to_color_name_enhanced(color_rgb, clothing_type)
                colors.append({
                    'rgb': color_rgb.tolist(),
                    'hex': f'#{color_rgb[0]:02x}{color_rgb[1]:02x}{color_rgb[2]:02x}',
                    'name': color_name,
                    'percentage': percentages[idx]
                })
            
            return colors
        except Exception as e:
            logger.error(f"K-means error: {e}")
            return []
    
    def get_dominant_color_advanced(self, image: np.ndarray) -> str:
        """Fast dominant color detection"""
        small = cv2.resize(image, (100, 100))
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        pixels = rgb.reshape(-1, 3)
        quantized = (pixels // 32) * 32
        unique, counts = np.unique(quantized, axis=0, return_counts=True)
        dominant = unique[np.argmax(counts)] + 16
        return self._rgb_to_color_name_enhanced(dominant, None)
    
    def _rgb_to_color_name_enhanced(self, rgb: np.ndarray, clothing_type: str = None) -> str:
        """Enhanced RGB to color name conversion"""
        r, g, b = rgb

        # Pink detection
        if r > 200 and g > 120 and g < 200 and b > 120:
            return "Hot Pink" if r > 230 else "Pink"
        
        # White/Light detection
        if r > 240 and g > 240 and b > 240:
            return "White"
        if r > 220 and g > 220 and b > 220:
            return "Off White"
        
        # Brown/Tan detection
        if 150 <= r <= 220 and 100 <= g <= 180 and 60 <= b <= 140:
            if r > 200 and g > 150:
                return "Tan"
            elif r > 180 and g > 130:
                return "Beige"
            return "Brown"
        
        # Red detection
        if r > 150 and g < 120 and b < 120:
            if r > 220:
                return "Bright Red"
            elif r > 190:
                return "Red"
            return "Dark Red"
        
        # Basic color mapping
        colors = [
            (255, 0, 0, "Red"), (0, 255, 0, "Green"), (0, 0, 255, "Blue"),
            (255, 255, 0, "Yellow"), (255, 165, 0, "Orange"), (128, 0, 128, "Purple"),
            (255, 192, 203, "Pink"), (0, 0, 0, "Black"), (128, 128, 128, "Gray"),
            (165, 42, 42, "Brown"), (255, 215, 0, "Gold"), (192, 192, 192, "Silver")
        ]
        
        min_distance = float('inf')
        best_match = "Unknown"
        
        for cr, cg, cb, name in colors:
            distance = ((r - cr) ** 2 + (g - cg) ** 2 + (b - cb) ** 2) ** 0.5
            if distance < min_distance:
                min_distance = distance
                best_match = name
        
        return best_match
    
    # ============================================================================
    # COMPLETE OUTFIT DETECTION
    # ============================================================================
    
    def detect_complete_outfit(self, image: np.ndarray) -> Dict:
        """
        Detect complete outfit using Vision API first
        """
        # Try Vision API first
        vision_result = self.analyze_with_vision_api(image)
        
        if vision_result.get('success') and not vision_result.get('use_fallback'):
            return self._detect_outfit_from_vision(image, vision_result)
        
        # Fallback to local detection
        return self._detect_outfit_local(image)
    
    def _detect_outfit_from_vision(self, image: np.ndarray, vision_result: Dict) -> Dict:
        """Extract outfit information from Vision API results"""
        
        outfit = {
            'person_confidence': 0,
            'upper': {},
            'lower': {},
            'footwear': {},
            'accessories': {},
            'colors': {}
        }
        
        # Check for person
        has_person = any(obj['name'].lower() == 'person' for obj in vision_result.get('objects', []))
        
        if not has_person:
            # Check labels for person
            has_person = any('person' in l['description'].lower() for l in vision_result.get('labels', []))
        
        if not has_person:
            return {'error': 'No person detected'}
        
        outfit['person_confidence'] = 0.8
        
        # Detect clothing from labels
        clothing_keywords = {
            'upper': ['shirt', 't-shirt', 'blouse', 'jacket', 'sweater', 'kurta', 'panjabi', 'sherwani'],
            'lower': ['jeans', 'pants', 'trousers', 'skirt', 'shorts', 'leggings'],
            'footwear': ['shoes', 'sneakers', 'boots', 'sandals', 'heels']
        }
        
        for label in vision_result.get('labels', []):
            label_lower = label['description'].lower()
            confidence = label['confidence']
            
            for category, keywords in clothing_keywords.items():
                for keyword in keywords:
                    if keyword in label_lower:
                        outfit[category] = {
                            'type': label['description'],
                            'confidence': confidence,
                            'primary_color': self._get_dominant_color_from_vision(vision_result)
                        }
                        break
        
        # Get colors
        if vision_result.get('colors'):
            outfit['colors'] = {
                'primary': self._get_dominant_color_from_vision(vision_result),
                'palette': vision_result['colors'][:3]
            }
        
        return outfit
    
    def _detect_outfit_local(self, image: np.ndarray) -> Dict:
        """Fallback outfit detection using local methods"""
        yolo_dets = self.detect_objects_local(image)
        person_bbox = None
        
        for det in yolo_dets:
            if det['label'] == 'person':
                person_bbox = det['bbox']
                break
        
        if not person_bbox:
            # Try CLIP-based detection
            has_person_clip = self.classify_with_vision(image, ["person", "human", "man", "woman"])
            clip_confidence = max(has_person_clip.values()) if has_person_clip else 0
            
            if clip_confidence > 0.5:
                h, w = image.shape[:2]
                person_bbox = [int(w*0.15), int(h*0.05), int(w*0.85), int(h*0.95)]
        
        if not person_bbox:
            return {'error': 'No person detected'}
        
        x1, y1, x2, y2 = person_bbox
        
        # Split body regions
        upper_body = image[y1:y1 + int((y2 - y1) * 0.5), x1:x2]
        lower_body = image[y1 + int((y2 - y1) * 0.5):y2, x1:x2]
        footwear_region = image[y2 - int((y2 - y1) * 0.15):y2, x1:x2]
        
        outfit = {
            'person_confidence': 0.8,
            'upper': {},
            'lower': {},
            'footwear': {},
            'accessories': {},
            'colors': {}
        }
        
        # Detect upper wear
        upper_items = self.classify_with_vision(upper_body, [
            "shirt", "t-shirt", "kurta", "panjabi", "sherwani", "jacket", "blouse"
        ])
        
        if upper_items:
            best_upper = max(upper_items, key=upper_items.get)
            if upper_items[best_upper] > 0.25:
                colors = self.detect_colors(upper_body)
                outfit['upper'] = {
                    'type': best_upper,
                    'confidence': upper_items[best_upper],
                    'primary_color': colors.get('primary_color', {}).get('name', 'Unknown') if colors else 'Unknown'
                }
        
        # Detect lower wear
        lower_items = self.classify_with_vision(lower_body, [
            "jeans", "pants", "trousers", "shorts", "skirt", "leggings", "paijama", "shalwar"
        ])
        
        if lower_items:
            best_lower = max(lower_items, key=lower_items.get)
            if lower_items[best_lower] > 0.3:
                colors = self.detect_colors(lower_body)
                outfit['lower'] = {
                    'type': best_lower,
                    'confidence': lower_items[best_lower],
                    'primary_color': colors.get('primary_color', {}).get('name', 'Unknown') if colors else 'Unknown'
                }
        
        # Detect footwear
        footwear_items = self.classify_with_vision(footwear_region, [
            "shoes", "sneakers", "boots", "sandals", "heels", "loafers"
        ])
        
        if footwear_items:
            best_footwear = max(footwear_items, key=footwear_items.get)
            if footwear_items[best_footwear] > 0.4:
                outfit['footwear'] = {
                    'type': best_footwear,
                    'confidence': footwear_items[best_footwear]
                }
        
        return outfit
    
    # ============================================================================
    # GROQ INTEGRATION
    # ============================================================================
    
    def analyze_with_groq(self, image: np.ndarray, question: str = None) -> str:
        """Use Groq for image understanding"""
        if not self.groq:
            return "Groq not available for image analysis"
        
        try:
            _, buffer = cv2.imencode('.jpg', image)
            image_base64 = base64.b64encode(buffer).decode('utf-8')
            
            prompt = question or "Describe this image in detail. What objects do you see? What is the main subject?"
            
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_base64}"}}
                    ]
                }
            ]
            
            response = self.groq.get_completion(
                messages, 
                model="llama-3.2-11b-vision-preview",
                max_tokens=500
            )
            return response
            
        except Exception as e:
            logger.error(f"Groq vision error: {e}")
            return f"Analysis failed: {e}"
    
    # ============================================================================
    # COMPREHENSIVE ANALYSIS
    # ============================================================================
    
    def analyze_complete(self, image: np.ndarray, use_ensemble: bool = True) -> Dict:
        """
        Complete image analysis with Vision API first, fallback to local
        """
        start_time = time.time()
        
        # Try Vision API first
        vision_result = self.analyze_with_vision_api(image)
        
        if vision_result.get('success') and not vision_result.get('use_fallback'):
            results = {
                'objects': vision_result.get('objects', []),
                'labels': vision_result.get('labels', []),
                'text': vision_result.get('text', ''),
                'safe_search': vision_result.get('safe_search', {}),
                'colors': vision_result.get('colors', []),
                'faces': vision_result.get('faces', []),
                'source': 'vision_api',
                'ensemble_used': False
            }
            
            # Add medical detection
            medical = self.detect_medical_products(image)
            results['medical_devices'] = [v for v in medical.values() if v.get('detected')]
            
            # Calculate confidence
            if results.get('labels'):
                results['confidence'] = sum(l['confidence'] for l in results['labels'][:3]) / 3
            else:
                results['confidence'] = 0.5
            
        else:
            # Fallback to local detection
            objects = self.detect_objects_local(image)
            medical = self._detect_medical_local(image, {})
            products = self._detect_products_local(image, use_ensemble)
            
            results = {
                'objects': objects,
                'medical_devices': [v for v in medical.values() if v.get('detected')],
                'products': products,
                'source': 'local_fallback',
                'ensemble_used': use_ensemble
            }
            
            confidences = [o['confidence'] for o in objects] if objects else [0.5]
            results['confidence'] = sum(confidences) / len(confidences) if confidences else 0.3
        
        # Use Groq for deep understanding if available
        if self.groq:
            understanding = self.analyze_with_groq(image)
            results['understanding'] = understanding
        
        # Update stats
        inference_time = time.time() - start_time
        self.stats['total_inferences'] += 1
        self.stats['avg_inference_time'] = (
            (self.stats['avg_inference_time'] * (self.stats['total_inferences'] - 1) + inference_time) 
            / self.stats['total_inferences']
        )
        
        results['inference_time_ms'] = inference_time * 1000
        
        return results
    

    # ============================================================================
    # LAYER 2: QUERY BUILDER METHODS
    # ============================================================================

    def build_search_query(self, image: np.ndarray, intent: str = 'commercial') -> Dict:
        """Build intelligent search query from image"""
        vision_result = self.analyze_with_vision_api(image)
        return self.query_builder.build_search_query(vision_result, intent)


    # ============================================================================
    # LAYER 3: KNOWLEDGE LAYER METHODS
    # ============================================================================

    def search_product_knowledge(self, product_name: str, query_context: Dict = None) -> Dict:
        """Search product knowledge using multiple sources"""
        return self.knowledge_layer.search_product_comprehensive(product_name, query_context)

    def verify_product_authenticity(self, product_info: Dict) -> Dict:
        """Verify product authenticity"""
        return self.knowledge_layer.verify_product_authenticity(product_info)

    def find_alternatives(self, product_name: str, budget: float = None) -> List[Dict]:
        """Find alternative products"""
        return self.knowledge_layer.get_product_alternatives(product_name, budget)


    # ============================================================================
    # LAYER 4: LLM REASONING METHODS
    # ============================================================================

    def analyze_with_llm(self, vision_result: Dict, knowledge: Dict, product_type: str = None) -> Dict:
        """Comprehensive LLM-based product analysis"""
        return self.llm_engine.analyze_product_comprehensive(vision_result, knowledge, product_type)

    def correct_detection_errors(self, vision_result: Dict, web_data: Dict) -> Dict:
        """Correct vision detection errors using LLM"""
        return self.llm_engine.correct_detection_errors(vision_result, web_data)

    def generate_product_description(self, product_info: Dict) -> str:
        """Generate professional product description"""
        return self.llm_engine.generate_product_description(product_info)

    def competitive_analysis(self, product_name: str, features: List, price: str, similar: List) -> Dict:
        """Perform competitive analysis"""
        return self.llm_engine.competitive_analysis(product_name, features, price, similar)


    # ============================================================================
    # COMPLETE PIPELINE METHOD
    # ============================================================================

    def analyze_full_pipeline(self, image: np.ndarray, intent: str = 'commercial') -> Dict:
        """
        Complete analysis through all 4 layers
        """
        
        print("\n" + "="*60)
        print("🚀 RUNNING COMPLETE 4-LAYER PIPELINE")
        print("="*60)
        
        # LAYER 1: Vision API
        print("\n📡 LAYER 1: Vision API Analysis")
        vision_result = self.analyze_with_vision_api(image)
        
        if not vision_result.get('success'):
            return {'error': 'Vision API failed', 'details': vision_result}
        
        # LAYER 2: Query Builder
        print("\n🔍 LAYER 2: Building Search Query")
        query_result = self.query_builder.build_search_query(vision_result, intent)
        print(f"   Query: {query_result['primary_query']}")
        print(f"   Product Type: {query_result['product_type']}")
        print(f"   Confidence: {query_result['confidence']:.1%}")
        
        # LAYER 3: Knowledge Layer
        print("\n🌐 LAYER 3: Searching Knowledge Base")

        # Get RGB from vision result
        vision_rgb = None
        if vision_result.get('colors') and len(vision_result['colors']) > 0:
            vision_rgb = vision_result['colors'][0]['rgb']
            print(f"   🎨 Primary RGB: {vision_rgb}")
            
            # Print all colors detected
            print(f"   🎨 All colors detected by Vision API:")
            for i, color in enumerate(vision_result['colors'][:5]):
                print(f"      {i+1}. RGB: {color['rgb']} (Confidence: {color['score']:.1%})")

        # Pass RGB to knowledge layer
        knowledge = self.knowledge_layer.search_product_comprehensive(
            query_result['primary_query'], 
            query_result,
            color_rgb=vision_rgb  # ADD THIS
        )
        
        print(f"   Brand: {knowledge.get('brand', 'Unknown')}")
        print(f"   Price: {knowledge.get('price', 'Unknown')}")
        print(f"   Description: {knowledge.get('description', '')[:100]}...")
        
        # LAYER 4: LLM Reasoning
        print("\n🧠 LAYER 4: LLM Analysis & Reasoning")
        analysis = self.llm_engine.analyze_product_comprehensive(
            vision_result, 
            knowledge, 
            query_result['product_type']
        )
        
        # ===== PRINT FULL LLM ANALYSIS =====
        print("\n" + "="*60)
        print("📋 LLM ANALYSIS OUTPUT")
        print("="*60)
        print(json.dumps(analysis, indent=2))
        
        # Final output
        return {
            'success': True,
            'vision': vision_result,
            'query': query_result,
            'knowledge': knowledge,
            'analysis': analysis,  # Full LLM analysis included here
            'product_name': analysis.get('product_name'),
            'category': analysis.get('category'),
            'color': analysis.get('color'),
            'confidence': analysis.get('confidence', 0),
            'description': analysis.get('description', '')
        }
    
    # ============================================================================
    # ASYNC PROCESSING
    # ============================================================================
    
    def _process_async_task(self, task: VisionTask):
        """Process async task"""
        try:
            if task.task_type == 'detect':
                result = {'objects': self.detect_objects_local(task.image)}
            elif task.task_type == 'medical':
                result = {'medical_devices': self.detect_medical_products(task.image)}
            elif task.task_type == 'products':
                result = {'products': self._detect_products_local(task.image, use_ensemble=True)}
            elif task.task_type == 'complete':
                result = self.analyze_complete(task.image)
            else:
                result = {'error': f'Unknown task type: {task.task_type}'}
            
            if task.callback:
                task.callback(result)
                
        except Exception as e:
            logger.error(f"Async task error: {e}")
            if task.callback:
                task.callback({'error': str(e)})
    
    def analyze_async(self, image: np.ndarray, callback: callable, 
                      analysis_type: str = 'complete') -> Optional[str]:
        """Submit async analysis task"""
        return self.realtime.submit_task(image, analysis_type, callback)
    
    # ============================================================================
    # DATABASE METHODS
    # ============================================================================
    
    def get_image_embedding(self, image: np.ndarray) -> Optional[np.ndarray]:
        """
        Extract image embedding vector for similarity search
        Works alongside Vision API - doesn't replace it
        """
        if not self.model_status.get('embedding', False):
            return None
        
        try:
            # Resize image for faster processing
            processed = self.realtime.adaptive_resolution(image, target_size=224)
            
            # Method 1: Using SentenceTransformer (recommended)
            if hasattr(self, 'embedding_model'):
                # Convert image to RGB and then to base64 or features
                pil_image = Image.fromarray(cv2.cvtColor(processed, cv2.COLOR_BGR2RGB))
                
                # For image embeddings, we need a vision model
                # SentenceTransformer is for text, so we need a different approach
                # Let's use a simple feature extractor instead
                import torch
                import torchvision.transforms as transforms
                import torchvision.models as models
                
                # Load a lightweight model once
                if not hasattr(self, '_feature_extractor'):
                    self._feature_extractor = models.resnet18(weights='IMAGENET1K_V1')
                    self._feature_extractor = torch.nn.Sequential(*list(self._feature_extractor.children())[:-1])
                    self._feature_extractor.eval()
                    if self.device == "cuda":
                        self._feature_extractor = self._feature_extractor.to(self.device)
                
                # Preprocess image
                transform = transforms.Compose([
                    transforms.Resize(224),
                    transforms.ToTensor(),
                    transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
                ])
                
                input_tensor = transform(pil_image).unsqueeze(0)
                if self.device == "cuda":
                    input_tensor = input_tensor.to(self.device)
                
                with torch.no_grad():
                    embedding = self._feature_extractor(input_tensor)
                    embedding = embedding.squeeze().cpu().numpy()
                
                # Normalize
                embedding = embedding / np.linalg.norm(embedding)
                return embedding
            
            # Method 2: Using CLIP (fallback)
            elif self.model_status.get('clip'):
                import torch
                pil_image = Image.fromarray(cv2.cvtColor(processed, cv2.COLOR_BGR2RGB))
                
                image_input = self.models['clip_processor_embed'](images=pil_image, return_tensors="pt")
                
                if self.device == "cuda":
                    image_input = {k: v.to(self.device) for k, v in image_input.items()}
                
                with torch.no_grad():
                    image_features = self.models['clip_embed'].get_image_features(**image_input)
                    image_features = image_features / image_features.norm(dim=-1, keepdim=True)
                
                return image_features.cpu().numpy()[0]
            
            # Method 3: Simple color histogram (fallback, no ML)
            else:
                # Convert to HSV and create histogram
                hsv = cv2.cvtColor(processed, cv2.COLOR_BGR2HSV)
                hist = cv2.calcHist([hsv], [0, 1], None, [180, 256], [0, 180, 0, 256])
                hist = cv2.normalize(hist, hist).flatten()
                return hist
                
        except Exception as e:
            logger.error(f"Embedding extraction error: {e}")
            return None
    
    def save_analysis_to_db(self, image: np.ndarray, source_name: str = None, 
                        min_confidence: float = 0.5) -> List[int]:
        """Save detected products with ALL Vision API colors"""
        if not self.product_db:
            return []
        
        saved_ids = []
        results = self.analyze_complete(image)
        vision_result = self.analyze_with_vision_api(image)
        
        # ===== Get ALL colors from Vision API =====
        all_colors_rgb = []
        all_colors_names = []
        
        if vision_result.get('colors') and len(vision_result['colors']) > 0:
            for i, color in enumerate(vision_result['colors'][:5]):
                rgb = color['rgb']
                score = color.get('score', 0)
                
                # Get accurate color name using ColorDetector
                color_name = self.knowledge_layer.color_detector.detect_color_name(rgb[0], rgb[1], rgb[2])
                
                all_colors_rgb.append({
                    'index': i + 1,
                    'rgb': rgb,
                    'score': score
                })
                all_colors_names.append(color_name)
                
                print(f"   🎨 Color {i+1}: {color_name} (RGB: {rgb}, Confidence: {score:.1%})")
            
            # Primary color is the first one
            primary_rgb = vision_result['colors'][0]['rgb']
            print(f"   🎨 Primary RGB: {primary_rgb}")
        
        # ===== Build color strings for database =====
        # Color column: comma-separated color names (e.g., "Gunmetal, Silver, Dark Charcoal")
        color_column_value = ', '.join(all_colors_names) if all_colors_names else None
        
        # rgb_values column: JSON array of all RGB codes
        rgb_values_column = json.dumps(all_colors_rgb) if all_colors_rgb else None
        
        # ===== Get the best product/label =====
        best_product = None
        best_confidence = 0
        
        # Check medical devices first
        for device in results.get('medical_devices', []):
            if device.get('detected') and device.get('confidence', 0) > best_confidence:
                best_confidence = device['confidence']
                best_product = {
                    'type': device.get('type', 'medical'),
                    'confidence': device['confidence']
                }
        
        # Then check products
        if not best_product:
            for product in results.get('products', []):
                if product.get('confidence', 0) > best_confidence:
                    best_confidence = product['confidence']
                    best_product = {
                        'type': product.get('type', 'product'),
                        'confidence': product['confidence']
                    }
        
        # Finally check labels
        if not best_product:
            for label in results.get('labels', []):
                if label['confidence'] > best_confidence and label['confidence'] >= min_confidence:
                    best_confidence = label['confidence']
                    best_product = {
                        'type': label['description'],
                        'confidence': label['confidence']
                    }
        
        # Save to database
        if best_product:
            embedding = self.get_image_embedding(image)
            
            product_id = self.product_db.save_product(
                category=best_product['type'],
                color=color_column_value,  # ← Comma-separated color names
                embedding=embedding,
                confidence=best_product['confidence'],
                source_image=source_name,
                name=best_product['type'],
                rgb_values=rgb_values_column  # ← JSON array of all RGB codes
            )
            
            if product_id:
                saved_ids.append(product_id)
                print(f"   ✅ Saved: {best_product['type']}")
                print(f"      Colors: {color_column_value}")
                print(f"      RGB Values: {rgb_values_column}")
        
        return saved_ids
        
    def detect_accurate_color(self, image: np.ndarray, product_bbox: List[int] = None) -> Dict:
        """
        Detect accurate color - returns Vision API RGB directly
        """
        # Get Vision API data
        vision_result = self.analyze_with_vision_api(image)
        
        # Return Vision API RGB directly
        if vision_result.get('colors') and len(vision_result['colors']) > 0:
            top_color = vision_result['colors'][0]
            rgb = top_color['rgb']
            confidence = top_color.get('score', 0.95)
            
            print(f"   🎨 Vision API RGB: {rgb}")
            return {
                'rgb': rgb,
                'confidence': confidence,
                'source': 'vision_api'
            }
        
        # Fallback: simple average
        if product_bbox and len(product_bbox) == 4:
            x1, y1, x2, y2 = [int(v) for v in product_bbox]
            h, w = image.shape[:2]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            if x2 > x1 and y2 > y1:
                roi = image[y1:y2, x1:x2]
            else:
                roi = image
        else:
            roi = image
        
        avg_rgb = np.mean(roi, axis=(0, 1)).astype(int)
        return {'rgb': avg_rgb.tolist(), 'confidence': 0.7, 'source': 'average'}
    
    # ============================================================================
    # PERFORMANCE STATISTICS
    # ============================================================================
    
    def get_performance_stats(self) -> Dict:
        """Get comprehensive performance statistics"""
        return {
            'engine': {
                'total_inferences': self.stats['total_inferences'],
                'avg_inference_ms': self.stats['avg_inference_time'] * 1000,
                'total_detections': self.stats['total_detections'],
                'errors': self.stats['errors'],
                'vision_api_used': self.stats['vision_api_used'],
                'fallback_used': self.stats['fallback_used'],
                'models_loaded': [k for k, v in self.model_status.items() if v]
            },
            'ensemble': self.ensemble.get_fusion_stats(),
            'realtime': self.realtime.get_stats(),
            'vision_api_quota_exceeded': self.vision_api.is_quota_exceeded() if self.vision_api else False
        }
    
    def reset_vision_quota(self):
        """Reset Vision API quota flag"""
        if self.vision_api:
            self.vision_api.reset_quota_flag()
    
    def shutdown(self):
        """Clean shutdown of all components"""
        if self.enable_async:
            self.realtime.stop()
        print("🛑 Lightweight Vision Engine v3.0 shutdown complete")
    
    # ============================================================================
    # FALLBACK METHODS (kept for compatibility)
    # ============================================================================
    
    def _classify_with_clip(self, image: np.ndarray, categories: List[str]) -> Dict[str, float]:
        """CLIP classification (fallback)"""
        if not self.model_status.get('clip'):
            return {}
        
        try:
            import torch
            processed = self.realtime.adaptive_resolution(image, target_size=224)
            pil_image = Image.fromarray(cv2.cvtColor(processed, cv2.COLOR_BGR2RGB))
            
            inputs = self.models['clip_processor'](
                text=categories, 
                images=pil_image, 
                return_tensors="pt",
                padding=True
            )
            
            if self.device == "cuda":
                inputs = {k: v.to(self.device) for k, v in inputs.items()}
            
            with torch.no_grad():
                outputs = self.models['clip'](**inputs)
                logits_per_image = outputs.logits_per_image / 0.6
                probs = logits_per_image.softmax(dim=1)
            
            results = {}
            for i, category in enumerate(categories):
                results[category] = float(probs[0][i])
            
            return results
        except Exception as e:
            logger.error(f"CLIP error: {e}")
            return {}
    
    def _classify_with_groq(self, image: np.ndarray, categories: List[str]) -> Dict[str, float]:
        """Groq classification (fallback)"""
        if not self.groq:
            return {}
        
        try:
            _, buffer = cv2.imencode('.jpg', image)
            image_base64 = base64.b64encode(buffer).decode('utf-8')
            
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": f"Classify this image into these categories: {categories}. Return ONLY a JSON object."},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_base64}"}}
                    ]
                }
            ]
            
            response = self.groq.get_completion(messages, max_tokens=300)
            
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
            return {}
        except Exception as e:
            logger.error(f"Groq error: {e}")
            return {}
        
    def find_similar_products(self, image: np.ndarray, top_k: int = 5) -> List[Dict]:
        """
        Find similar products in database using image embedding
        """
        if not self.product_db:
            logger.warning("Product database not configured")
            return []
        
        print(f"   🔍 find_similar_products() called with image shape: {image.shape}")
        
        embedding = self.get_image_embedding(image)
        if embedding is None:
            print(f"   ❌ get_image_embedding() returned None")
            return []
        
        print(f"   ✅ Embedding extracted, shape: {embedding.shape}")
        
        results = self.product_db.find_similar_products(embedding, top_k)
        print(f"   📊 Database returned {len(results)} results")
        
        return results


# ============================================================================
# PRODUCT DATABASE STORAGE
# ============================================================================

class ProductDatabase:
    """
    Handles storing product information from vision analysis to MySQL
    """
    
    def __init__(self, db_config: Dict):
        self.db_config = db_config
        self.connection = None
        self.vision_engine = None
        self._connect()
        self._ensure_table()
    
    def _connect(self):
        """Create database connection"""
        try:
            import mysql.connector
            from mysql.connector import Error
            self.connection = mysql.connector.connect(**self.db_config)
            logger.info("✅ Product database connected")
        except Exception as e:
            logger.error(f"❌ Product database connection failed: {e}")
            self.connection = None
    
    def _ensure_table(self):
        """Ensure products table exists with rgb_values column"""
        if not self.connection:
            return
        
        try:
            cursor = self.connection.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    name TEXT,
                    category TEXT,
                    color TEXT,
                    size TEXT,
                    brand TEXT,
                    price FLOAT,
                    image_url TEXT,
                    embedding TEXT,
                    source_image TEXT,
                    confidence FLOAT,
                    rgb_values TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_category (category(255)),
                    INDEX idx_color (color(255))
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            
            # Check if rgb_values column exists
            cursor.execute("SHOW COLUMNS FROM products LIKE 'rgb_values'")
            if not cursor.fetchone():
                cursor.execute("ALTER TABLE products ADD COLUMN rgb_values TEXT")
                print("   ✅ Added rgb_values column to products table")
            
            # Check other columns
            cursor.execute("SHOW COLUMNS FROM products LIKE 'embedding'")
            if not cursor.fetchone():
                cursor.execute("ALTER TABLE products ADD COLUMN embedding TEXT")
            
            cursor.execute("SHOW COLUMNS FROM products LIKE 'source_image'")
            if not cursor.fetchone():
                cursor.execute("ALTER TABLE products ADD COLUMN source_image TEXT")
            
            cursor.execute("SHOW COLUMNS FROM products LIKE 'confidence'")
            if not cursor.fetchone():
                cursor.execute("ALTER TABLE products ADD COLUMN confidence FLOAT")
            
            self.connection.commit()
            cursor.close()
            logger.info("✅ Products table verified with rgb_values column")
        except Exception as e:
            logger.error(f"❌ Table error: {e}")
    
    def save_product(self, category: str, color: str = None, embedding: np.ndarray = None, 
                 confidence: float = None, source_image: str = None,
                 name: str = None, skip_duplicate_check: bool = False,
                 rgb_values: str = None) -> Optional[int]:
        """Save detected product to database with ALL colors"""
        if not self.connection:
            return None
        
        # If no name provided, create one
        if name is None:
            name = f"{category}"
        
        # Check for duplicate
        if not skip_duplicate_check and embedding is not None:
            existing_id = self.check_duplicate(embedding, threshold=0.95)
            if existing_id:
                # Update existing product's colors if provided
                if rgb_values or color:
                    cursor = self.connection.cursor()
                    if rgb_values:
                        cursor.execute(
                            "UPDATE products SET rgb_values = %s WHERE id = %s",
                            (rgb_values, existing_id)
                        )
                    if color:
                        cursor.execute(
                            "UPDATE products SET color = %s WHERE id = %s",
                            (color, existing_id)
                        )
                    self.connection.commit()
                    cursor.close()
                    print(f"   🔄 Updated existing product ID {existing_id}")
                return existing_id
        
        try:
            cursor = self.connection.cursor()
            embedding_json = json.dumps(embedding.tolist()) if embedding is not None else None
            
            query = """
                INSERT INTO products (name, category, color, embedding, confidence, source_image, rgb_values)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """
            values = (name, category, color, embedding_json, confidence, source_image, rgb_values)
            
            cursor.execute(query, values)
            self.connection.commit()
            
            product_id = cursor.lastrowid
            cursor.close()
            
            logger.info(f"✅ Product saved: {category}")
            logger.info(f"   Colors: {color}")
            logger.info(f"   RGB Values: {rgb_values}")
            return product_id
            
        except Exception as e:
            logger.error(f"❌ Failed to save product: {e}")
            return None
        
        
    def find_similar_products(self, embedding: np.ndarray, top_k: int = 5) -> List[Dict]:
        """
        Find similar products using embedding similarity
        """
        if not self.connection or embedding is None:
            return []
        
        try:
            cursor = self.connection.cursor(dictionary=True)
            
            # ===== ADD 'embedding' to SELECT =====
            cursor.execute("""
                SELECT id, name, category, color, confidence, source_image, created_at, embedding
                FROM products 
                WHERE embedding IS NOT NULL AND embedding != ''
                ORDER BY created_at DESC
                LIMIT 1000
            """)
            products = cursor.fetchall()
            cursor.close()
            
            if not products:
                print(f"   ⚠️ No products with embeddings found")
                return []
            
            # Calculate similarities
            results = []
            for product in products:
                try:
                    # Now product['embedding'] exists!
                    prod_embedding = np.array(json.loads(product['embedding']))
                    similarity = np.dot(embedding, prod_embedding) / (np.linalg.norm(embedding) * np.linalg.norm(prod_embedding))
                    
                    results.append({
                        'id': product['id'],
                        'name': product['name'],
                        'category': product['category'],
                        'color': product['color'],
                        'confidence': product['confidence'],
                        'similarity': float(similarity),
                        'created_at': str(product['created_at'])
                    })
                except Exception as e:
                    print(f"   ⚠️ Error processing product {product.get('id')}: {e}")
                    continue
            
            results.sort(key=lambda x: x['similarity'], reverse=True)
            return results[:top_k]
            
        except Exception as e:
            print(f"   ❌ Similarity search error: {e}")
            return []
        
    def check_duplicate(self, embedding: np.ndarray, threshold: float = 0.95) -> Optional[int]:
        """
        Check if similar product already exists using cosine similarity
        """
        if not self.connection or embedding is None:
            return None
        
        try:
            cursor = self.connection.cursor(dictionary=True)
            
            # Get all products with embeddings
            cursor.execute("SELECT id, name, category, color, embedding FROM products WHERE embedding IS NOT NULL")
            products = cursor.fetchall()
            cursor.close()
            
            best_match_id = None
            best_similarity = 0
            
            for product in products:
                try:
                    prod_embedding = np.array(json.loads(product['embedding']))
                    # Cosine similarity
                    similarity = np.dot(embedding, prod_embedding) / (np.linalg.norm(embedding) * np.linalg.norm(prod_embedding))
                    
                    if similarity >= threshold and similarity > best_similarity:
                        best_similarity = similarity
                        best_match_id = product['id']
                        logger.info(f"⚠️ Duplicate found! ID: {product['id']} (similarity: {similarity:.3f})")
                except:
                    continue
            
            return best_match_id
                
        except Exception as e:
            logger.error(f"Duplicate check error: {e}")
            return None

    def update_product_color(self, product_id: int, color: str) -> bool:
        """Update product color if it was Unknown"""
        if not self.connection:
            return False
        
        try:
            cursor = self.connection.cursor()
            cursor.execute(
                "UPDATE products SET color = %s WHERE id = %s AND (color = 'Unknown' OR color IS NULL)",
                (color, product_id)
            )
            self.connection.commit()
            cursor.close()
            return True
        except Exception as e:
            logger.error(f"Failed to update color: {e}")
            return False

# ============================================================================
# INTEGRATION FUNCTION
# ============================================================================

def integrate_lightweight_vision(brain_hub, groq_client, enable_async=True, 
                                 vision_api_key=VISION_API_KEY):
    """Integration function for Enhanced Lightweight Vision Engine v3.0"""
    try:
        vision_engine = LightweightVisionEngine(
            groq_client=groq_client, 
            use_groq_fallback=True,
            enable_async=enable_async,
            vision_api_key=vision_api_key
        )
        brain_hub.lightweight_vision = vision_engine
        
        # Add convenience methods
        brain_hub.analyze_image = vision_engine.analyze_complete
        brain_hub.detect_medical = vision_engine.detect_medical_products
        brain_hub.analyze_image_async = vision_engine.analyze_async
        brain_hub.get_vision_stats = vision_engine.get_performance_stats
        
        logger.info("✅ Enhanced Lightweight Vision Engine v3.0 integrated (with Google Cloud Vision API)")
        return vision_engine
    except Exception as e:
        logger.error(f"Failed to integrate: {e}")
        return None


# ============================================================================
# TEST FUNCTION
# ============================================================================

def test_enhanced_vision():
    """Test the enhanced lightweight vision engine with Vision API"""
    print("\n" + "="*60)
    print("TESTING ENHANCED LIGHTWEIGHT VISION ENGINE v3.0")
    print("WITH GOOGLE CLOUD VISION API")
    print("="*60)
    
    # Create engine
    engine = LightweightVisionEngine(groq_client=None, enable_async=False)
    
    # Create test image
    print("\n📸 Creating test image...")
    image = np.zeros((480, 640, 3), dtype=np.uint8)
    cv2.rectangle(image, (50, 50), (200, 200), (0, 255, 0), -1)
    cv2.putText(image, "Test Vision API", (250, 400), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
    
    print("\n✅ Engine ready")
    print(f"   Vision API: {'✓' if engine.model_status.get('vision_api') else '✗'}")
    print(f"   YOLO: {'✓' if engine.model_status.get('yolo') else '✗'}")
    print(f"   CLIP: {'✓' if engine.model_status.get('clip') else '✗'}")
    print(f"   Groq: {'✓' if engine.model_status.get('groq') else '✗'}")
    
    # Test analysis
    print("\n" + "="*60)
    print("TESTING COMPLETE ANALYSIS")
    print("="*60)
    
    results = engine.analyze_complete(image)
    print(f"\n📊 Results:")
    print(f"   Source: {results.get('source', 'unknown')}")
    print(f"   Objects: {len(results.get('objects', []))}")
    print(f"   Labels: {len(results.get('labels', []))}")
    print(f"   Medical Devices: {len(results.get('medical_devices', []))}")
    print(f"   Confidence: {results.get('confidence', 0):.2f}")
    print(f"   Inference Time: {results.get('inference_time_ms', 0):.1f}ms")
    
    if results.get('labels'):
        print(f"\n🏷️ Top Labels:")
        for label in results['labels'][:5]:
            print(f"   - {label['description']}: {label['confidence']:.1%}")
    
    if results.get('text'):
        print(f"\n📝 OCR Text: {results['text'][:100]}...")
    
    if results.get('safe_search'):
        print(f"\n🛡️ Safe Search: {results['safe_search']}")
    
    # Show stats
    print("\n" + "="*60)
    print("PERFORMANCE STATISTICS")
    print("="*60)
    stats = engine.get_performance_stats()
    print(f"\n📈 Engine Stats:")
    print(f"   Total Inferences: {stats['engine']['total_inferences']}")
    print(f"   Avg Inference: {stats['engine']['avg_inference_ms']:.1f}ms")
    print(f"   Vision API Used: {stats['engine']['vision_api_used']}")
    print(f"   Fallback Used: {stats['engine']['fallback_used']}")
    print(f"   Models: {stats['engine']['models_loaded']}")
    
    engine.shutdown()
    return engine


if __name__ == "__main__":
    test_enhanced_vision()