#!/usr/bin/env python3
"""
Utility script to add product links (Google Shopping, Amazon, AliExpress) to existing CSV.

Usage:
    python add_product_links.py output_products.csv

This will add link columns to the CSV and search for AliExpress suppliers.
"""

import sys
import time
import re
import json
import requests
import pandas as pd
from bs4 import BeautifulSoup
from typing import List, Dict

# Request settings
REQUEST_DELAY = 1.5  # Seconds between requests to be respectful
USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'


def get_google_shopping_link(product_name: str) -> str:
    """Generate Google Shopping search link for a product."""
    query = requests.utils.quote(product_name)
    return f"https://www.google.com/search?tbm=shop&q={query}"


def get_amazon_link(product_name: str) -> str:
    """Generate Amazon search link for a product."""
    query = product_name.replace(' ', '+')
    return f"https://www.amazon.com/s?k={query}"


def search_aliexpress(product_name: str, max_results: int = 5) -> List[Dict[str, str]]:
    """
    Search AliExpress for suppliers of a product - AGGRESSIVE MULTI-STRATEGY APPROACH.
    MUST find actual product links.
    
    Returns list of dictionaries with 'title', 'url', 'price', 'orders'.
    """
    suppliers = []
    seen_urls = set()
    
    # Clean and prepare search terms - more variations
    search_terms = [
        product_name,  # Original
        product_name.split(',')[0].strip(),  # Remove extra descriptors
        ' '.join(product_name.split()[:5]),  # First 5 words
        ' '.join(product_name.split()[:3]),  # First 3 words
        product_name.replace(',', '').replace('-', ' '),  # Remove punctuation
    ]
    
    # Remove duplicates while preserving order
    seen_terms = set()
    unique_terms = []
    for term in search_terms:
        if term not in seen_terms and len(term) > 2:
            seen_terms.add(term)
            unique_terms.append(term)
    search_terms = unique_terms
    
    for search_term in search_terms:
        if len(suppliers) >= max_results:
            break
            
        try:
            query = requests.utils.quote(search_term)
            
            # Try multiple URL formats and endpoints (including mobile)
            urls_to_try = [
                f"https://www.aliexpress.com/wholesale?SearchText={query}",
                f"https://m.aliexpress.com/wholesale?SearchText={query}",  # Mobile site
                f"https://www.aliexpress.com/w/wholesale-{query}.html",
                f"https://www.aliexpress.com/af/{query}.html",
                f"https://www.aliexpress.com/wholesale?trafficChannel=main&d=y&CatId=0&SearchText={query}",
            ]
            
            for url in urls_to_try:
                if len(suppliers) >= max_results:
                    break
                
                headers = {
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Accept-Encoding': 'gzip, deflate, br',
                    'Connection': 'keep-alive',
                    'Upgrade-Insecure-Requests': '1',
                    'Referer': 'https://www.aliexpress.com/',
                    'Sec-Fetch-Dest': 'document',
                    'Sec-Fetch-Mode': 'navigate',
                    'Sec-Fetch-Site': 'same-origin',
                    'Cache-Control': 'max-age=0',
                }
                
                session = requests.Session()
                session.headers.update(headers)
                response = session.get(url, timeout=25, allow_redirects=True)
                response.raise_for_status()
                
                html_content = response.text
                soup = BeautifulSoup(html_content, 'html.parser')
                
                # Save HTML for debugging if needed (commented out)
                # if not suppliers:
                #     with open(f'debug_{search_term[:20]}.html', 'w', encoding='utf-8') as f:
                #         f.write(html_content)
                
                # STRATEGY 1: Extract from JSON-LD and script tags with JSON data
                script_tags = soup.find_all('script')
                product_ids = set()
                
                for script in script_tags:
                    if not script.string:
                        continue
                    
                    script_text = script.string
                    
                    # Look for product IDs in various formats - more patterns
                    id_patterns = [
                        r'(?:itemId|productId|goodsId|id)["\']?\s*[:=]\s*["\']?(\d{8,15})',
                        r'"/item/(\d{8,15})\.html"',
                        r'/item/(\d{8,15})',
                        r'"productId":\s*"(\d{8,15})"',
                        r'product_id["\']?\s*[:=]\s*["\']?(\d{8,15})',
                        r'itemId["\']?\s*:\s*["\']?(\d{8,15})',
                        r'goodsId["\']?\s*:\s*["\']?(\d{8,15})',
                        r'"id":\s*(\d{8,15})',
                        r'item_id["\']?\s*[:=]\s*["\']?(\d{8,15})',
                        r'/(\d{8,15})\.html',
                    ]
                    
                    for pattern in id_patterns:
                        ids = re.findall(pattern, script_text)
                        product_ids.update(ids)
                    
                    # Look for full URLs in scripts
                    url_patterns = [
                        r'https?://[^"\s<>]+\.aliexpress\.com/item/[^"\s<>]+\.html',
                        r'https?://[^"\s<>]+/item/\d+[^"\s<>]*\.html',
                        r'["\'](https?://[^"\s]+/item/\d+\.html)["\']',
                    ]
                    
                    for pattern in url_patterns:
                        urls = re.findall(pattern, script_text)
                        for url_found in urls[:max_results * 3]:
                            url_found = url_found.strip('"\'')
                            if url_found not in seen_urls and '/item/' in url_found:
                                if not any(skip in url_found.lower() for skip in ['category', 'search', 'wholesale', 'preview']):
                                    seen_urls.add(url_found)
                                    suppliers.append({
                                        'title': product_name,
                                        'url': url_found,
                                        'price': 'N/A',
                                        'orders': 'N/A'
                                    })
                
                # STRATEGY 2: Extract product IDs and construct URLs
                if len(suppliers) < max_results and product_ids:
                    for product_id in list(product_ids)[:max_results * 2]:
                        product_url = f"https://www.aliexpress.com/item/{product_id}.html"
                        if product_url not in seen_urls:
                            seen_urls.add(product_url)
                            suppliers.append({
                                'title': product_name,
                                'url': product_url,
                                'price': 'N/A',
                                'orders': 'N/A'
                            })
                            if len(suppliers) >= max_results:
                                break
                
                # STRATEGY 3: Parse all links in HTML
                if len(suppliers) < max_results:
                    all_links = soup.find_all('a', href=True)
                    
                    for link_elem in all_links:
                        if len(suppliers) >= max_results:
                            break
                        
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
                        
                        # Must be actual product page
                        if '/item/' in link and (link.endswith('.html') or 'item/' in link):
                            # Validate it has product ID
                            match = re.search(r'/item/(\d{8,15})', link)
                            if match and not any(skip in link.lower() for skip in ['category', 'search', 'wholesale', 'preview']):
                                seen_urls.add(link)
                                
                                # Get title
                                title = link_elem.get_text(strip=True)
                                if not title or len(title) < 3:
                                    parent = link_elem.find_parent(['div', 'li', 'article', 'section'])
                                    if parent:
                                        for tag in ['h1', 'h2', 'h3', 'h4', 'div', 'span']:
                                            title_elem = parent.find(tag, class_=lambda x: x and ('title' in str(x).lower() or 'name' in str(x).lower()) if x else False)
                                            if title_elem:
                                                title = title_elem.get_text(strip=True)
                                                if title and len(title) > 3:
                                                    break
                                
                                if not title or len(title) < 3:
                                    title = product_name
                                
                                suppliers.append({
                                    'title': title[:150],
                                    'url': link,
                                    'price': 'N/A',
                                    'orders': 'N/A'
                                })
                
                # STRATEGY 4: Aggressive regex on raw HTML
                if len(suppliers) < max_results:
                    patterns = [
                        r'https?://[^"\s<>]+\.aliexpress\.com/item/\d{8,15}[^"\s<>]*\.html',
                        r'https?://[^"\s<>]+/item/\d{8,15}\.html',
                        r'["\'](https?://[^"\s]+/item/\d{8,15}\.html)["\']',
                    ]
                    
                    for pattern in patterns:
                        urls_found = re.findall(pattern, html_content)
                        for url in urls_found[:max_results * 3]:
                            url = url.strip('"\'<>')
                            if url not in seen_urls and '/item/' in url:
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
                        if len(suppliers) >= max_results:
                            break
                
                if suppliers:
                    break  # Found results, no need to try other URLs
                
                time.sleep(0.5)  # Small delay between URL attempts
            
            if suppliers:
                break  # Found results, no need to try other search terms
                
        except Exception as e:
            continue  # Try next search term
        
        time.sleep(REQUEST_DELAY)
    
    # Extract prices if we have suppliers
    if suppliers:
        try:
            price_patterns = [
                r'\$[\d,]+\.?\d*',
                r'USD\s*[\d,]+\.?\d*',
                r'CNY\s*[\d,]+\.?\d*',
                r'¥[\d,]+\.?\d*',
            ]
            # Price extraction would require visiting each product page
            # For now, leave as N/A
        except:
            pass
    
    return suppliers[:max_results]


def add_links_to_csv(input_csv: str, output_csv: str = None):
    """
    Add product links to an existing CSV file.
    
    Args:
        input_csv: Path to input CSV file
        output_csv: Path to output CSV file (defaults to input_csv with _with_links suffix)
    """
    if output_csv is None:
        output_csv = input_csv.replace('.csv', '_with_links.csv')
    
    print(f"Reading products from: {input_csv}")
    df = pd.read_csv(input_csv)
    
    if 'product_name' not in df.columns:
        print("Error: CSV must have a 'product_name' column")
        return
    
    print(f"Found {len(df)} products")
    
    # Check if link columns already exist
    has_google = 'google_shopping_link' in df.columns
    has_amazon = 'amazon_link' in df.columns
    has_aliexpress = 'aliexpress_link' in df.columns
    
    # Initialize link columns if they don't exist
    if not has_google:
        df['google_shopping_link'] = ''
    if not has_amazon:
        df['amazon_link'] = ''
    if not has_aliexpress:
        df['aliexpress_link'] = ''
    
    # Add supplier details columns
    if 'aliexpress_supplier_name' not in df.columns:
        df['aliexpress_supplier_name'] = ''
    if 'aliexpress_price' not in df.columns:
        df['aliexpress_price'] = ''
    
    print("\n" + "=" * 80)
    print("ADDING PRODUCT LINKS")
    print("=" * 80)
    
    # Process each product
    for idx, row in df.iterrows():
        product_name = str(row['product_name'])
        print(f"\n[{idx + 1}/{len(df)}] Processing: {product_name}")
        
        # Generate search links (always available)
        if not has_google or pd.isna(row.get('google_shopping_link')) or row.get('google_shopping_link') == '':
            df.at[idx, 'google_shopping_link'] = get_google_shopping_link(product_name)
        
        if not has_amazon or pd.isna(row.get('amazon_link')) or row.get('amazon_link') == '':
            df.at[idx, 'amazon_link'] = get_amazon_link(product_name)
        
        # ALIEXPRESS IS PRIMARY - Search aggressively
        if not has_aliexpress or pd.isna(row.get('aliexpress_link')) or row.get('aliexpress_link') == '' or 'wholesale?SearchText' in str(row.get('aliexpress_link', '')):
            print(f"   🔍 Searching AliExpress (PRIMARY)...")
            suppliers = search_aliexpress(product_name, max_results=5)
            
            if suppliers:
                # Use the first (most relevant) supplier
                best_supplier = suppliers[0]
                df.at[idx, 'aliexpress_link'] = best_supplier.get('url', '')
                df.at[idx, 'aliexpress_supplier_name'] = best_supplier.get('title', '')
                df.at[idx, 'aliexpress_price'] = best_supplier.get('price', 'N/A')
                
                print(f"   ✅ FOUND: {best_supplier.get('url', '')[:80]}...")
                if len(suppliers) > 1:
                    print(f"      ({len(suppliers)} product links found)")
            else:
                # Retry with simplified product name
                simplified_name = product_name.split(',')[0].split('-')[0].strip()
                if simplified_name != product_name and len(simplified_name) > 3:
                    print(f"   🔄 Retrying with simplified name: '{simplified_name}'...")
                    suppliers = search_aliexpress(simplified_name, max_results=5)
                    
                    if suppliers:
                        best_supplier = suppliers[0]
                        df.at[idx, 'aliexpress_link'] = best_supplier.get('url', '')
                        df.at[idx, 'aliexpress_supplier_name'] = best_supplier.get('title', '')
                        df.at[idx, 'aliexpress_price'] = best_supplier.get('price', 'N/A')
                        print(f"   ✅ FOUND (retry): {best_supplier.get('url', '')[:80]}...")
                    else:
                        df.at[idx, 'aliexpress_link'] = ''
                        df.at[idx, 'aliexpress_supplier_name'] = ''
                        df.at[idx, 'aliexpress_price'] = ''
                        print(f"   ⚠️  No product links found after retry")
                else:
                    # Last resort: Try searching for generic product type
                    generic_keywords = []
                    name_lower = product_name.lower()
                    
                    # Extract product type keywords
                    if 'eyeliner' in name_lower or 'liner' in name_lower:
                        generic_keywords.append('liquid eyeliner')
                        generic_keywords.append('eyeliner pen')
                    if 'makeup' in name_lower:
                        generic_keywords.append('makeup')
                    
                    # Try generic search
                    for keyword in generic_keywords[:2]:  # Limit to 2 attempts
                        print(f"   🔄 Trying generic search: '{keyword}'...")
                        suppliers = search_aliexpress(keyword, max_results=3)
                        if suppliers:
                            best_supplier = suppliers[0]
                            df.at[idx, 'aliexpress_link'] = best_supplier.get('url', '')
                            df.at[idx, 'aliexpress_supplier_name'] = best_supplier.get('title', '')
                            df.at[idx, 'aliexpress_price'] = best_supplier.get('price', 'N/A')
                            print(f"   ✅ FOUND (generic): {best_supplier.get('url', '')[:80]}...")
                            break
                    
                    if pd.isna(df.at[idx, 'aliexpress_link']) or df.at[idx, 'aliexpress_link'] == '':
                        df.at[idx, 'aliexpress_link'] = ''
                        df.at[idx, 'aliexpress_supplier_name'] = ''
                        df.at[idx, 'aliexpress_price'] = ''
                        print(f"   ⚠️  No product links found (may need manual search)")
        
        # Progress update every 10 products
        if (idx + 1) % 10 == 0:
            print(f"\n   Progress: {idx + 1}/{len(df)} products processed...")
    
    # Reorder columns - AliExpress is PRIMARY
    column_order = [
        'product_name',
        'aliexpress_link',  # PRIMARY - moved to front
        'aliexpress_supplier_name',
        'aliexpress_price',
        'demand_score',
        'competition_score',
        'final_score',
        'source_signals_used',
        'google_shopping_link',
        'amazon_link',
    ]
    
    # Add any remaining columns
    existing_cols = list(df.columns)
    for col in column_order:
        if col not in existing_cols:
            column_order.remove(col)
    
    other_cols = [col for col in existing_cols if col not in column_order]
    final_column_order = [col for col in column_order if col in df.columns] + other_cols
    
    df = df[final_column_order]
    
    # Save to output file
    df.to_csv(output_csv, index=False)
    print("\n" + "=" * 80)
    print(f"✅ Results saved to: {output_csv}")
    print(f"   Total products: {len(df)}")
    
    # Count actual product links (not empty, not search URLs)
    actual_links = df[(df['aliexpress_link'].notna()) & 
                      (df['aliexpress_link'] != '') & 
                      (~df['aliexpress_link'].str.contains('wholesale?SearchText', na=False))]
    print(f"   ✅ Products with ACTUAL AliExpress links: {len(actual_links)}")
    print(f"   ⚠️  Products without links: {len(df) - len(actual_links)}")
    print("\n   NOTE: AliExpress links are PRIMARY output - shown first in CSV")
    print("=" * 80)


def main():
    """Main entry point."""
    if len(sys.argv) < 2:
        print("Usage: python add_product_links.py <input_csv> [output_csv]")
        print("\nExample:")
        print("  python add_product_links.py output_products.csv")
        print("  python add_product_links.py output_products.csv output_with_links.csv")
        sys.exit(1)
    
    input_csv = sys.argv[1]
    output_csv = sys.argv[2] if len(sys.argv) > 2 else None
    
    try:
        add_links_to_csv(input_csv, output_csv)
    except KeyboardInterrupt:
        print("\n\nOperation cancelled by user.")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()
