#!/usr/bin/env python3
"""
Product Discovery Script for Dropshipping Workflow

This script discovers and ranks products in a given category using free public data sources.

Installation:
    pip install pytrends requests beautifulsoup4 pandas numpy

Usage:
    python discover_products.py

The script will prompt for a product category and output ranked products to console and CSV.
"""

import time
import re
from typing import List, Dict, Tuple
from collections import Counter, defaultdict
from datetime import datetime, timedelta

try:
    from pytrends.request import TrendReq
    import requests
    from bs4 import BeautifulSoup
    import pandas as pd
    import numpy as np
except ImportError as e:
    print(f"Error: Missing required library. Install with: pip install pytrends requests beautifulsoup4 pandas numpy")
    print(f"Missing: {e}")
    exit(1)

# ============================================================================
# CONFIGURATION
# ============================================================================

# Scoring weights
DEMAND_WEIGHT = 0.7
COMPETITION_WEIGHT = 0.3

# Google Trends settings
TRENDS_TIMEFRAME = 'today 3-m'  # Last 3 months
TRENDS_GEO = ''  # Worldwide

# Request settings
REQUEST_DELAY = 1  # Seconds between requests to be respectful
USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'

# ============================================================================
# KEYWORD EXPANSION
# ============================================================================

def expand_keywords(category: str) -> List[str]:
    """
    Expand a product category into related search terms.
    
    Args:
        category: Base product category (e.g., "fitness accessories")
        
    Returns:
        List of expanded search terms
    """
    # Normalize category
    category = category.lower().strip()
    
    # Modifiers to create variations
    modifiers = [
        "best", "top", "popular", "trending", "new", "portable", 
        "compact", "for home", "professional", "affordable", "premium"
    ]
    
    # Category-specific expansions
    expansions = [category]
    
    # Add modifier variations
    for modifier in modifiers:
        expansions.append(f"{modifier} {category}")
        expansions.append(f"{category} {modifier}")
    
    # Add common product-related terms
    product_terms = ["buy", "review", "2024", "2025"]
    for term in product_terms:
        expansions.append(f"{category} {term}")
    
    # Remove duplicates while preserving order
    seen = set()
    unique_expansions = []
    for exp in expansions:
        if exp not in seen:
            seen.add(exp)
            unique_expansions.append(exp)
    
    return unique_expansions[:20]  # Limit to 20 terms


# ============================================================================
# GOOGLE TRENDS ANALYSIS
# ============================================================================

def get_trends_data(keywords: List[str]) -> Dict[str, Dict]:
    """
    Fetch Google Trends data for keywords.
    
    Args:
        keywords: List of keywords to analyze
        
    Returns:
        Dictionary mapping keywords to trend data
    """
    trends_data = {}
    
    try:
        pytrends = TrendReq(hl='en-US', tz=360)
        
        # Process keywords in batches (Google Trends limits to 5 at a time)
        batch_size = 5
        for i in range(0, len(keywords), batch_size):
            batch = keywords[i:i+batch_size]
            
            try:
                pytrends.build_payload(batch, cat=0, timeframe=TRENDS_TIMEFRAME, geo=TRENDS_GEO)
                
                # Get interest over time
                interest_df = pytrends.interest_over_time()
                
                # Get related queries
                related_queries = pytrends.related_queries()
                
                for keyword in batch:
                    keyword_data = {
                        'interest_over_time': None,
                        'rising_queries': [],
                        'average_interest': 0,
                        'trend_growth': 0
                    }
                    
                    if not interest_df.empty and keyword in interest_df.columns:
                        # Calculate average interest
                        keyword_series = interest_df[keyword].dropna()
                        if len(keyword_series) > 0:
                            keyword_data['average_interest'] = float(keyword_series.mean())
                            
                            # Calculate trend growth (comparing first half to second half)
                            if len(keyword_series) > 4:
                                mid = len(keyword_series) // 2
                                first_half = keyword_series[:mid].mean()
                                second_half = keyword_series[mid:].mean()
                                if first_half > 0:
                                    keyword_data['trend_growth'] = (second_half - first_half) / first_half
                    
                    # Extract rising queries
                    if keyword in related_queries and related_queries[keyword]['rising'] is not None:
                        rising_df = related_queries[keyword]['rising']
                        if not rising_df.empty:
                            keyword_data['rising_queries'] = rising_df['query'].tolist()[:10]
                    
                    trends_data[keyword] = keyword_data
                
                time.sleep(REQUEST_DELAY)  # Be respectful to Google Trends
                
            except Exception as e:
                print(f"Warning: Error processing trends batch: {e}")
                continue
                
    except Exception as e:
        print(f"Warning: Google Trends unavailable: {e}")
    
    return trends_data


# ============================================================================
# GOOGLE SHOPPING SCRAPING
# ============================================================================

def scrape_google_shopping(query: str, max_results: int = 20) -> List[str]:
    """
    Scrape product names from Google Shopping search results.
    
    Args:
        query: Search query
        max_results: Maximum number of products to extract
        
    Returns:
        List of product names
    """
    products = []
    
    try:
        # Google Shopping search URL
        url = f"https://www.google.com/search?tbm=shop&q={requests.utils.quote(query)}"
        
        headers = {
            'User-Agent': USER_AGENT,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        }
        
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.content, 'html.parser')
        
        # Find product titles in Google Shopping results
        # Google Shopping uses various selectors - try multiple approaches
        selectors = [
            'h3',  # Product titles are often in h3 tags
            '.sh-dgr__content h3',
            '.sh-dgr__content h4',
            '[data-docid] h3',
            '.hBUZL',
            '.Lq5OHe',
            'a h3',
            '.tAxDx',
        ]
        
        seen_texts = set()
        
        for selector in selectors:
            elements = soup.select(selector)
            for elem in elements[:max_results * 2]:  # Check more elements
                text = elem.get_text(strip=True)
                if text and len(text) > 5 and text not in seen_texts:
                    # Clean up the text
                    text = re.sub(r'\s+', ' ', text)
                    # Filter out non-product text
                    if not any(skip in text.lower() for skip in ['google', 'shopping', 'filter', 'sort', 'search']):
                        products.append(text)
                        seen_texts.add(text)
                        if len(products) >= max_results:
                            break
            
            if len(products) >= max_results:
                break
        
        # If no products found, try a simpler approach - look for any meaningful h3/h4
        if not products:
            for tag in soup.find_all(['h3', 'h4']):
                text = tag.get_text(strip=True)
                if text and 10 < len(text) < 100 and text not in seen_texts:
                    if not any(skip in text.lower() for skip in ['google', 'shopping', 'filter', 'sort', 'search', 'results']):
                        products.append(text)
                        seen_texts.add(text)
                        if len(products) >= max_results:
                            break
        
        time.sleep(REQUEST_DELAY)
        
    except Exception as e:
        print(f"Warning: Error scraping Google Shopping for '{query}': {e}")
    
    return products[:max_results]


# ============================================================================
# AMAZON BEST SELLERS SCRAPING
# ============================================================================

def scrape_amazon_bestsellers(category: str) -> List[str]:
    """
    Scrape product names from Amazon Best Sellers pages.
    
    Args:
        category: Product category to search
        
    Returns:
        List of product names
    """
    products = []
    
    try:
        # Amazon Best Sellers URL (generic category search)
        # We'll use the search results page sorted by "Best Sellers"
        query = category.replace(' ', '+')
        url = f"https://www.amazon.com/s?k={query}&s=exact-aware-popularity-rank"
        
        headers = {
            'User-Agent': USER_AGENT,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        }
        
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.content, 'html.parser')
        
        # Amazon product title selectors (updated for current structure)
        selectors = [
            'h2 a span',  # Product titles in search results
            '.s-title-instructions-style h2 a span',
            '[data-component-type="s-product-image"] + div h2 a span',
            'h2.a-size-mini a span.a-text-normal',
            '.a-size-base-plus.a-color-base.a-text-normal',
            '[data-cy="title-recipe"] h2 a span',
            '.s-result-item h2 a span',
        ]
        
        seen_texts = set()
        
        for selector in selectors:
            elements = soup.select(selector)
            for elem in elements[:100]:  # Check more elements
                text = elem.get_text(strip=True)
                if text and len(text) > 5 and text not in seen_texts:
                    # Clean up the text
                    text = re.sub(r'\s+', ' ', text)
                    # Filter out non-product text
                    if not any(skip in text.lower() for skip in ['amazon', 'filter', 'sort', 'search', 'results', 'department']):
                        products.append(text)
                        seen_texts.add(text)
            
            if len(products) >= 50:
                break
        
        # Fallback: try to find any h2 with links that look like products
        if not products:
            for h2 in soup.find_all('h2', limit=100):
                link = h2.find('a')
                if link:
                    spans = link.find_all('span')
                    for span in spans:
                        text = span.get_text(strip=True)
                        if text and 10 < len(text) < 150 and text not in seen_texts:
                            if not any(skip in text.lower() for skip in ['amazon', 'filter', 'sort', 'search']):
                                products.append(text)
                                seen_texts.add(text)
                                if len(products) >= 50:
                                    break
                    if len(products) >= 50:
                        break
        
        time.sleep(REQUEST_DELAY)
        
    except Exception as e:
        print(f"Warning: Error scraping Amazon for '{category}': {e}")
    
    return products[:50]


# ============================================================================
# REDDIT SEARCH (PUBLIC JSON API)
# ============================================================================

def search_reddit(query: str, max_results: int = 50) -> List[Dict]:
    """
    Search Reddit using public JSON API (no authentication required).
    
    Args:
        query: Search query
        max_results: Maximum number of results
        
    Returns:
        List of post dictionaries with title, score, created_utc
    """
    posts = []
    
    try:
        # Reddit search JSON endpoint
        url = f"https://www.reddit.com/search.json"
        params = {
            'q': query,
            'limit': min(max_results, 100),  # Reddit API limit
            'sort': 'relevance'
        }
        
        headers = {
            'User-Agent': USER_AGENT,
        }
        
        response = requests.get(url, params=params, headers=headers, timeout=10)
        response.raise_for_status()
        
        data = response.json()
        
        if 'data' in data and 'children' in data['data']:
            for child in data['data']['children']:
                if 'data' in child:
                    post_data = child['data']
                    posts.append({
                        'title': post_data.get('title', ''),
                        'score': post_data.get('score', 0),
                        'created_utc': post_data.get('created_utc', 0),
                        'subreddit': post_data.get('subreddit', ''),
                        'num_comments': post_data.get('num_comments', 0)
                    })
        
        time.sleep(REQUEST_DELAY)
        
    except Exception as e:
        print(f"Warning: Error searching Reddit for '{query}': {e}")
    
    return posts


def extract_products_from_reddit(posts: List[Dict], category: str) -> Tuple[Dict[str, Dict], List[str]]:
    """
    Extract product mentions from Reddit posts.
    
    Args:
        posts: List of Reddit post dictionaries
        category: Product category for context
        
    Returns:
        Tuple of (dictionary mapping product names to mention data, list of product names)
    """
    product_mentions = defaultdict(lambda: {'count': 0, 'total_score': 0, 'recent_count': 0})
    product_names = []  # List of actual product names extracted
    
    current_time = time.time()
    recent_threshold = 30 * 24 * 60 * 60  # 30 days in seconds
    
    # Common product-related patterns in Reddit titles
    product_patterns = [
        r'\b(the\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\s+(?:for|review|routine|recommendation)',
        r'\b(best|top|recommended|favorite)\s+([A-Z][a-z]+(?:\s+[a-z]+){1,4})',
        r'\[([A-Z][a-z]+(?:\s+[A-Z]?[a-z]+){1,4})\]',  # [Product Name] format
    ]
    
    for post in posts:
        title = post['title']
        title_lower = title.lower()
        score = post['score']
        created_utc = post['created_utc']
        is_recent = (current_time - created_utc) < recent_threshold
        
        # Extract product names using patterns
        for pattern in product_patterns:
            matches = re.finditer(pattern, title, re.IGNORECASE)
            for match in matches:
                # Get the product name part
                if match.lastindex >= 2:
                    product_name = match.group(2)
                elif match.lastindex >= 1:
                    product_name = match.group(1)
                else:
                    product_name = match.group(0)
                
                product_name = product_name.strip()
                if 5 < len(product_name) < 80:  # Reasonable product name length
                    normalized = normalize_product_name(product_name)
                    if normalized and normalized not in ['best', 'top', 'recommended', 'favorite', 'review']:
                        product_mentions[normalized]['count'] += 1
                        product_mentions[normalized]['total_score'] += score
                        if is_recent:
                            product_mentions[normalized]['recent_count'] += 1
                        if product_name not in product_names:
                            product_names.append(product_name)
        
        # Also extract 2-4 word phrases that might be products
        words = re.findall(r'\b[a-z]{3,}\b', title_lower)
        
        # Look for product-like phrases (2-4 words)
        for n_words in [2, 3, 4]:
            for i in range(len(words) - n_words + 1):
                phrase = ' '.join(words[i:i+n_words])
                if len(phrase) > 8 and len(phrase) < 50:  # Reasonable length
                    # Filter common non-product phrases
                    skip_words = ['what', 'where', 'when', 'how', 'why', 'should', 'does', 'will', 
                                 'this', 'that', 'these', 'those', 'can', 'could', 'would']
                    if not phrase.split()[0] in skip_words:
                        product_mentions[phrase]['count'] += 1
                        product_mentions[phrase]['total_score'] += score
                        if is_recent:
                            product_mentions[phrase]['recent_count'] += 1
                        # Add capitalized version to product names
                        capitalized = ' '.join(w.capitalize() for w in phrase.split())
                        if capitalized not in product_names:
                            product_names.append(capitalized)
    
    return dict(product_mentions), product_names


# ============================================================================
# PRODUCT NORMALIZATION AND DEDUPLICATION
# ============================================================================

def normalize_product_name(name: str) -> str:
    """
    Normalize product name for deduplication.
    
    Args:
        name: Product name
        
    Returns:
        Normalized product name
    """
    # Convert to lowercase
    normalized = name.lower()
    
    # Remove common prefixes/suffixes
    normalized = re.sub(r'^(best|top|new|premium|professional|portable|compact)\s+', '', normalized)
    normalized = re.sub(r'\s+(review|buy|2024|2025|sale|discount)$', '', normalized)
    
    # Remove extra whitespace
    normalized = re.sub(r'\s+', ' ', normalized).strip()
    
    return normalized


def deduplicate_products(products: List[str]) -> Dict[str, List[str]]:
    """
    Deduplicate similar products.
    
    Args:
        products: List of product names
        
    Returns:
        Dictionary mapping normalized names to original names
    """
    normalized_map = defaultdict(list)
    
    for product in products:
        normalized = normalize_product_name(product)
        if normalized and len(normalized) > 5:  # Filter very short names
            normalized_map[normalized].append(product)
    
    # For each normalized name, keep the most common original form
    deduplicated = {}
    for normalized, originals in normalized_map.items():
        # Use the most common original name
        most_common = Counter(originals).most_common(1)[0][0]
        deduplicated[normalized] = most_common
    
    return deduplicated


# ============================================================================
# DEMAND SCORING
# ============================================================================

def calculate_demand_score(
    product: str,
    trends_data: Dict[str, Dict],
    reddit_mentions: Dict[str, Dict],
    keywords: List[str]
) -> float:
    """
    Calculate demand score for a product.
    
    Args:
        product: Product name
        trends_data: Google Trends data
        reddit_mentions: Reddit mention data
        keywords: List of keywords used in search
        
    Returns:
        Demand score (0-1)
    """
    scores = []
    
    # 1. Trend growth signal
    product_lower = product.lower()
    trend_growth = 0
    trend_count = 0
    
    for keyword, data in trends_data.items():
        if keyword.lower() in product_lower or product_lower in keyword.lower():
            growth = data.get('trend_growth', 0)
            if growth > 0:
                trend_growth += growth
                trend_count += 1
    
    if trend_count > 0:
        avg_growth = trend_growth / trend_count
        # Normalize growth to 0-1 range (assuming max growth of 2.0 = 200%)
        normalized_growth = min(max(avg_growth / 2.0, 0), 1)
        scores.append(normalized_growth * 0.4)  # 40% weight
    
    # 2. Reddit mention signal
    normalized_product = normalize_product_name(product)
    if normalized_product in reddit_mentions:
        mention_data = reddit_mentions[normalized_product]
        mention_count = mention_data['count']
        recent_count = mention_data['recent_count']
        total_score = mention_data['total_score']
        
        # Normalize mention count (assuming max 100 mentions = 1.0)
        mention_score = min(mention_count / 100.0, 1.0) * 0.3  # 30% weight
        
        # Recency bonus
        recency_score = min(recent_count / 50.0, 1.0) * 0.2  # 20% weight
        
        # Engagement score (upvotes)
        engagement_score = min(total_score / 1000.0, 1.0) * 0.1  # 10% weight
        
        scores.extend([mention_score, recency_score, engagement_score])
    
    # If no signals found, return a small base score
    if not scores:
        return 0.1
    
    # Return average of all scores, capped at 1.0
    return min(sum(scores), 1.0)


# ============================================================================
# PRODUCT LINKS AND SUPPLIER SEARCH
# ============================================================================

def get_google_shopping_link(product_name: str) -> str:
    """
    Generate Google Shopping search link for a product.
    
    Args:
        product_name: Product name to search
        
    Returns:
        Google Shopping search URL
    """
    query = requests.utils.quote(product_name)
    return f"https://www.google.com/search?tbm=shop&q={query}"


def get_amazon_link(product_name: str) -> str:
    """
    Generate Amazon search link for a product.
    
    Args:
        product_name: Product name to search
        
    Returns:
        Amazon search URL
    """
    query = product_name.replace(' ', '+')
    return f"https://www.amazon.com/s?k={query}"


def search_aliexpress(product_name: str, max_results: int = 5) -> List[Dict[str, str]]:
    """
    Search AliExpress for suppliers of a product.
    
    Args:
        product_name: Product name to search
        max_results: Maximum number of results to return
        
    Returns:
        List of dictionaries with 'title', 'url', 'price', 'orders'
        Returns empty list if no actual product links found (no search URLs).
    """
    suppliers = []
    
    try:
        query = requests.utils.quote(product_name)
        url = f"https://www.aliexpress.com/wholesale?SearchText={query}"
        
        headers = {
            'User-Agent': USER_AGENT,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Referer': 'https://www.aliexpress.com/',
        }
        
        response = requests.get(url, headers=headers, timeout=20)
        response.raise_for_status()
        
        html_content = response.text
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Strategy 1: Find product IDs and URLs in script tags
        script_tags = soup.find_all('script')
        product_ids = set()
        
        for script in script_tags:
            if script.string:
                # Look for product IDs (typically 8-15 digit numbers)
                ids = re.findall(r'(?:itemId|productId|goodsId)[":\s]+(\d{8,15})', script.string)
                product_ids.update(ids)
                
                # Look for /item/ URLs directly in scripts
                item_urls = re.findall(r'https?://[^"\s]+/item/[^"\s]+\.html', script.string)
                for item_url in item_urls[:max_results * 2]:
                    if item_url not in [s['url'] for s in suppliers]:
                        suppliers.append({
                            'title': product_name,
                            'url': item_url,
                            'price': 'N/A',
                            'orders': 'N/A'
                        })
                        if len(suppliers) >= max_results:
                            break
        
        # Strategy 2: Extract product IDs and construct URLs
        if len(suppliers) < max_results and product_ids:
            for product_id in list(product_ids)[:max_results]:
                product_url = f"https://www.aliexpress.com/item/{product_id}.html"
                if product_url not in [s['url'] for s in suppliers]:
                    suppliers.append({
                        'title': product_name,
                        'url': product_url,
                        'price': 'N/A',
                        'orders': 'N/A'
                    })
                    if len(suppliers) >= max_results:
                        break
        
        # Strategy 3: Find links in HTML with /item/ pattern
        if len(suppliers) < max_results:
            all_links = soup.find_all('a', href=True)
            seen_urls = set([s['url'] for s in suppliers])
            
            for link_elem in all_links:
                link = link_elem.get('href', '')
                
                if not link or link in seen_urls:
                    continue
                
                # Make absolute URL
                if link.startswith('//'):
                    link = 'https:' + link
                elif link.startswith('/'):
                    link = 'https://www.aliexpress.com' + link
                elif not link.startswith('http'):
                    continue
                
                # Look for actual product/item pages - must have /item/ and .html
                if '/item/' in link and link.endswith('.html'):
                    # Skip search/category pages
                    if any(skip in link.lower() for skip in ['category', 'search', 'wholesale', 'preview']):
                        continue
                    
                    # Must have product ID in URL (numbers before .html)
                    if re.search(r'/item/(\d+)\.html', link):
                        seen_urls.add(link)
                        
                        # Get title
                        title = link_elem.get_text(strip=True)
                        if not title or len(title) < 3:
                            # Try parent elements
                            parent = link_elem.find_parent(['div', 'li', 'article'])
                            if parent:
                                title_elem = parent.find(['h1', 'h2', 'h3', 'div'], class_=lambda x: x and ('title' in str(x).lower() if x else False))
                                if title_elem:
                                    title = title_elem.get_text(strip=True)
                        
                        if not title or len(title) < 3:
                            title = product_name
                        
                        suppliers.append({
                            'title': title[:150],
                            'url': link,
                            'price': 'N/A',
                            'orders': 'N/A'
                        })
                        if len(suppliers) >= max_results:
                            break
        
        # Strategy 4: Try regex on raw HTML for product URLs
        if len(suppliers) < max_results:
            product_url_pattern = r'https?://[^"\s<>]+/item/\d+\.html'
            urls_found = re.findall(product_url_pattern, html_content)
            seen_urls = set([s['url'] for s in suppliers])
            
            for url in urls_found[:max_results * 2]:
                url = url.rstrip('"\'')  # Clean up
                if url not in seen_urls and '/item/' in url and url.endswith('.html'):
                    if not any(skip in url.lower() for skip in ['category', 'search', 'wholesale']):
                        seen_urls.add(url)
                        suppliers.append({
                            'title': product_name,
                            'url': url,
                            'price': 'N/A',
                            'orders': 'N/A'
                        })
                        if len(suppliers) >= max_results:
                            break
        
        suppliers = suppliers[:max_results]
        
        # Try to extract price information from the page
        if suppliers:
            price_patterns = [
                r'\$[\d,]+\.?\d*',
                r'USD\s*[\d,]+\.?\d*',
                r'¥[\d,]+\.?\d*',
            ]
            
            for price_pattern in price_patterns:
                prices = re.findall(price_pattern, html_content)
                if prices:
                    for i, supplier in enumerate(suppliers[:len(prices)]):
                        if supplier['price'] == 'N/A':
                            supplier['price'] = prices[i][:20]
                    break
        
        time.sleep(REQUEST_DELAY)
        
    except Exception as e:
        print(f"   Warning: Error searching AliExpress for '{product_name}': {e}")
        return []  # Return empty list instead of search URL
    
    # Only return actual product links, no search URLs
    return suppliers


def is_valid_product_name(product_name: str) -> bool:
    """
    Filter out invalid product names that are just random word combinations.
    
    Args:
        product_name: Product name to validate
        
    Returns:
        True if the product name seems valid
    """
    name_lower = product_name.lower()
    
    # Filter out common non-product phrases
    invalid_patterns = [
        r'^(daughter|found|broken|any|anything|missing|isn|apartment|she|he|they|we|you|i|this|that|these|those)',
        r'(daughter|found|broken|apartment|she|he)$',
        r'^(what|where|when|how|why|should|does|will|can|could|would)',
        r'(suggest|anyone|anyone suggest)',
        r'^(buy this|this kit|kit start|start learning|start how|even start)',
        r'^(your main|main hobby|department|experience)',
    ]
    
    for pattern in invalid_patterns:
        if re.match(pattern, name_lower):
            return False
    
    # Must be reasonable length
    if len(product_name) < 5 or len(product_name) > 100:
        return False
    
    # Should have at least 2 words for a product name
    words = product_name.split()
    if len(words) < 2:
        return False
    
    # Should not be all lowercase single letters or numbers
    if re.match(r'^[a-z]+$', name_lower) and len(name_lower) < 4:
        return False
    
    return True


# ============================================================================
# COMPETITION SCORING
# ============================================================================

def calculate_competition_score(
    product: str,
    google_shopping_results: Dict[str, int],
    amazon_results: Dict[str, int]
) -> float:
    """
    Calculate competition score (higher = more competition = worse).
    
    Args:
        product: Product name
        google_shopping_results: Dictionary mapping products to result counts
        amazon_results: Dictionary mapping products to result counts
        
    Returns:
        Competition score (0-1, where 1 = high competition)
    """
    normalized_product = normalize_product_name(product)
    
    # Get result counts
    google_count = google_shopping_results.get(normalized_product, 0)
    amazon_count = amazon_results.get(normalized_product, 0)
    
    # Normalize counts (assuming max 1000 results = high competition)
    google_score = min(google_count / 1000.0, 1.0)
    amazon_score = min(amazon_count / 1000.0, 1.0)
    
    # Average the two scores
    competition_score = (google_score + amazon_score) / 2.0
    
    return competition_score


# ============================================================================
# MAIN DISCOVERY LOGIC
# ============================================================================

def discover_products(category: str) -> pd.DataFrame:
    """
    Main function to discover and rank products.
    
    Args:
        category: Product category to search
        
    Returns:
        DataFrame with ranked products
    """
    print(f"\n🔍 Discovering products in category: '{category}'")
    print("=" * 60)
    
    # Step 1: Keyword Expansion
    print("\n[1/6] Expanding keywords...")
    keywords = expand_keywords(category)
    print(f"   Generated {len(keywords)} search terms")
    
    # Step 2: Trend Analysis
    print("\n[2/6] Analyzing Google Trends...")
    trends_data = get_trends_data(keywords)
    print(f"   Analyzed trends for {len(trends_data)} keywords")
    
    # Step 3: Product Extraction
    print("\n[3/6] Extracting products from Google Shopping...")
    all_google_products = []
    for keyword in keywords[:5]:  # Limit to avoid too many requests
        products = scrape_google_shopping(keyword, max_results=20)
        all_google_products.extend(products)
        print(f"   Found {len(products)} products for '{keyword}'")
        time.sleep(REQUEST_DELAY)
    
    print("\n[4/6] Extracting products from Amazon Best Sellers...")
    amazon_products = scrape_amazon_bestsellers(category)
    print(f"   Found {len(amazon_products)} products from Amazon")
    
    # Combine and deduplicate
    all_products = all_google_products + amazon_products
    print(f"\n   Total products found: {len(all_products)}")
    
    deduplicated = deduplicate_products(all_products)
    print(f"   After deduplication: {len(deduplicated)} unique products")
    
    # Step 4: Reddit Analysis
    print("\n[5/6] Analyzing Reddit mentions...")
    all_reddit_posts = []
    for keyword in keywords[:3]:  # Limit Reddit searches
        posts = search_reddit(keyword, max_results=50)
        all_reddit_posts.extend(posts)
        time.sleep(REQUEST_DELAY)
    
    reddit_mentions, reddit_products = extract_products_from_reddit(all_reddit_posts, category)
    print(f"   Found mentions for {len(reddit_mentions)} potential products")
    print(f"   Extracted {len(reddit_products)} product names from Reddit")
    
    # Add Reddit products to the product pool if Google/Amazon failed
    if len(deduplicated) == 0 and reddit_products:
        print("   Using Reddit products as primary source...")
        all_products.extend(reddit_products[:50])  # Add top Reddit products
        deduplicated = deduplicate_products(all_products)
        print(f"   After adding Reddit products: {len(deduplicated)} unique products")
    
    # Step 5: Competition Analysis
    print("\n[6/6] Analyzing competition...")
    google_shopping_results = {}
    amazon_results = {}
    
    # Sample products for competition analysis (to avoid too many requests)
    sample_products = list(deduplicated.values())[:20] if deduplicated else []
    
    for product in sample_products:
        # Count Google Shopping results (simplified - count products found)
        normalized = normalize_product_name(product)
        google_shopping_results[normalized] = all_google_products.count(product) * 10  # Rough estimate
        amazon_results[normalized] = amazon_products.count(product) * 10  # Rough estimate
    
    # Step 6: Scoring and Ranking
    print("\n[7/7] Scoring and ranking products...")
    results = []
    
    # If still no products, use Reddit mentions directly (but filter better)
    if not deduplicated and reddit_mentions:
        print("   Using Reddit mentions as product candidates...")
        # Sort by mention count and score
        sorted_mentions = sorted(reddit_mentions.items(), 
                                key=lambda x: (x[1]['count'], x[1]['total_score']), 
                                reverse=True)[:50]  # Check more candidates
        
        for normalized, mention_data in sorted_mentions:
            # Use the normalized name as product name (capitalize first letters)
            product_name = ' '.join(word.capitalize() for word in normalized.split())
            
            # Filter out invalid product names
            if is_valid_product_name(product_name):
                deduplicated[normalized] = product_name
                if len(deduplicated) >= 30:  # Limit to top 30 valid products
                    break
    
    if not deduplicated:
        print("   Warning: No products found from any source.")
        # Return empty DataFrame with correct structure
        return pd.DataFrame(columns=['rank', 'product_name', 'demand_score', 'competition_score', 'final_score', 'source_signals_used', 'google_shopping_link', 'amazon_link', 'aliexpress_link'])
    
    # Filter products by validity before scoring
    valid_products = {}
    for normalized, product_name in deduplicated.items():
        if is_valid_product_name(product_name):
            valid_products[normalized] = product_name
    
    if not valid_products:
        print("   Warning: No valid products found after filtering.")
        return pd.DataFrame(columns=['rank', 'product_name', 'demand_score', 'competition_score', 'final_score', 'source_signals_used', 'google_shopping_link', 'amazon_link', 'aliexpress_link'])
    
    print(f"   Processing {len(valid_products)} valid products...")
    
    for normalized, product_name in valid_products.items():
        # Calculate scores
        demand_score = calculate_demand_score(product_name, trends_data, reddit_mentions, keywords)
        competition_score = calculate_competition_score(
            product_name, google_shopping_results, amazon_results
        )
        
        # Final score: demand - competition (weighted)
        final_score = (demand_score * DEMAND_WEIGHT) - (competition_score * COMPETITION_WEIGHT)
        
        # Determine which signals were used
        signals_used = []
        if normalized in reddit_mentions:
            signals_used.append('reddit')
        if any(kw.lower() in product_name.lower() for kw in keywords if kw in trends_data):
            signals_used.append('trends')
        if normalized in google_shopping_results:
            signals_used.append('google_shopping')
        if normalized in amazon_results:
            signals_used.append('amazon')
        
        # Get product links
        google_link = get_google_shopping_link(product_name)
        amazon_link = get_amazon_link(product_name)
        
        # Search AliExpress for actual product links
        aliexpress_link = ""
        
        # For top 30 products, try to get actual product links
        if len(results) < 30:
            try:
                suppliers = search_aliexpress(product_name, max_results=1)
                if suppliers and 'url' in suppliers[0]:
                    aliexpress_link = suppliers[0]['url']
                    time.sleep(REQUEST_DELAY)  # Rate limiting
            except Exception as e:
                # Leave empty if scraping fails (no search URLs)
                pass
        
        results.append({
            'product_name': product_name,
            'demand_score': round(demand_score, 3),
            'competition_score': round(competition_score, 3),
            'final_score': round(final_score, 3),
            'source_signals_used': ', '.join(signals_used) if signals_used else 'minimal',
            'google_shopping_link': google_link,
            'amazon_link': amazon_link,
            'aliexpress_link': aliexpress_link
        })
    
    # Create DataFrame and sort by final score
    if not results:
        print("   Warning: No products could be scored.")
        return pd.DataFrame(columns=['rank', 'product_name', 'demand_score', 'competition_score', 'final_score', 'source_signals_used', 'google_shopping_link', 'amazon_link', 'aliexpress_link'])
    
    df = pd.DataFrame(results)
    
    # Ensure all required columns exist
    if 'final_score' not in df.columns:
        print("   Warning: Missing 'final_score' column, creating empty DataFrame.")
        return pd.DataFrame(columns=['rank', 'product_name', 'demand_score', 'competition_score', 'final_score', 'source_signals_used'])
    
    df = df.sort_values('final_score', ascending=False).reset_index(drop=True)
    df['rank'] = range(1, len(df) + 1)
    
    # Reorder columns
    column_order = ['rank', 'product_name', 'demand_score', 'competition_score', 'final_score', 'source_signals_used', 'google_shopping_link', 'amazon_link', 'aliexpress_link']
    df = df[[col for col in column_order if col in df.columns]]
    
    return df


# ============================================================================
# OUTPUT FORMATTING
# ============================================================================

def print_results(df: pd.DataFrame):
    """
    Print results to console in a formatted table.
    
    Args:
        df: DataFrame with product results
    """
    print("\n" + "=" * 80)
    print("RANKED PRODUCT DISCOVERY RESULTS")
    print("=" * 80)
    
    if df.empty:
        print("\nNo products found. Try a different category.")
        return
    
    # Print top 20 results
    top_results = df.head(20)
    
    print(f"\n{'Rank':<6} {'Product Name':<40} {'Demand':<8} {'Competition':<12} {'Score':<8}")
    print("-" * 80)
    
    for _, row in top_results.iterrows():
        product_name = row['product_name'][:37] + "..." if len(row['product_name']) > 40 else row['product_name']
        print(f"{int(row['rank']):<6} {product_name:<40} {row['demand_score']:<8.3f} {row['competition_score']:<12.3f} {row['final_score']:<8.3f}")
    
    print(f"\nShowing top {len(top_results)} of {len(df)} products")
    
    # Show links for top 5 products
    if 'aliexpress_link' in df.columns:
        print("\n" + "=" * 80)
        print("TOP PRODUCT LINKS")
        print("=" * 80)
        top_5 = df.head(5)
        for _, row in top_5.iterrows():
            print(f"\n{row['product_name']}:")
            if 'google_shopping_link' in row:
                print(f"  Google Shopping: {row['google_shopping_link']}")
            if 'amazon_link' in row:
                print(f"  Amazon: {row['amazon_link']}")
            if 'aliexpress_link' in row:
                print(f"  AliExpress: {row['aliexpress_link']}")
    
    print("=" * 80)


# ============================================================================
# MAIN ENTRY POINT
# ============================================================================

def main():
    """Main entry point for the script."""
    print("\n" + "=" * 60)
    print("PRODUCT DISCOVERY SCRIPT")
    print("=" * 60)
    
    # Get user input
    category = input("\nEnter product category: ").strip()
    
    if not category:
        print("Error: Category cannot be empty.")
        return
    
    try:
        # Discover products
        df = discover_products(category)
        
        # Print results
        print_results(df)
        
        # Save to CSV
        output_file = "output_products.csv"
        if not df.empty:
            # Remove 'rank' column for CSV (it's just for display)
            csv_df = df.drop('rank', axis=1) if 'rank' in df.columns else df
            csv_df.to_csv(output_file, index=False)
            print(f"\n✅ Results saved to: {output_file}")
        else:
            print("\n⚠️  No results to save.")
        
    except KeyboardInterrupt:
        print("\n\nOperation cancelled by user.")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()

