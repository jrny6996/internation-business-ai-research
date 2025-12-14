#!/usr/bin/env python3
"""
Utility script to add product links (Google Shopping, Amazon, AliExpress) to existing CSV.

Usage:
    python add_product_links.py output_products.csv

This will add link columns to the CSV and search for AliExpress suppliers.
"""

import sys
import time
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
    Search AliExpress for suppliers of a product.
    
    Returns list of dictionaries with 'title', 'url', 'price', 'orders'.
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
        }
        
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.content, 'html.parser')
        
        # Multiple selector strategies for AliExpress products
        selectors = [
            'a[href*="/item/"]',
            '.product-item a',
            '.item-title',
            'a.item-title',
            '[data-widget-cid="shop15111"] a',
            'h3 a[href*="/item/"]',
        ]
        
        links_found = []
        seen_urls = set()
        
        for selector in selectors:
            elements = soup.select(selector)
            for elem in elements[:max_results * 3]:  # Check more elements
                link = elem.get('href')
                if not link:
                    link_elem = elem.find('a')
                    if link_elem:
                        link = link_elem.get('href')
                
                if link and link not in seen_urls:
                    # Make absolute URL
                    if link.startswith('//'):
                        link = 'https:' + link
                    elif link.startswith('/'):
                        link = 'https://www.aliexpress.com' + link
                    elif not link.startswith('http'):
                        continue
                    
                    # Only include actual product pages, not search pages
                    if '/item/' in link or '/product/' in link:
                        seen_urls.add(link)
                        
                        # Get title
                        title_elem = elem if elem.name == 'a' else elem.find('a') or elem
                        title = title_elem.get_text(strip=True) if title_elem else 'Product'
                        
                        if title and len(title) > 3:
                            links_found.append({
                                'title': title[:150],
                                'url': link,
                                'price': 'N/A',
                                'orders': 'N/A'
                            })
                            if len(links_found) >= max_results:
                                break
            
            if len(links_found) >= max_results:
                break
        
        suppliers = links_found[:max_results]
        
        # Try to extract price information
        price_selectors = [
            '.price-current',
            '.price',
            '[data-widget-cid="shop15114"]',
            '.notranslate',
        ]
        
        for selector in price_selectors:
            price_elements = soup.select(selector)
            for i, price_elem in enumerate(price_elements[:max_results * 2]):
                price_text = price_elem.get_text(strip=True)
                # Look for price-like patterns
                if '$' in price_text or 'USD' in price_text or any(char.isdigit() for char in price_text):
                    if i < len(suppliers):
                        suppliers[i]['price'] = price_text[:20]
        
        time.sleep(REQUEST_DELAY)
        
    except Exception as e:
        print(f"   Warning: Error searching AliExpress for '{product_name}': {e}")
    
    # Always return at least the search URL
    if not suppliers:
        suppliers.append({
            'title': f'AliExpress search for "{product_name}"',
            'url': f"https://www.aliexpress.com/wholesale?SearchText={query}",
            'price': 'N/A',
            'orders': 'N/A'
        })
    
    return suppliers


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
        
        # Search AliExpress for actual product links
        if not has_aliexpress or pd.isna(row.get('aliexpress_link')) or row.get('aliexpress_link') == '':
            print(f"   Searching AliExpress...")
            suppliers = search_aliexpress(product_name, max_results=3)
            
            if suppliers:
                # Use the first (most relevant) supplier
                best_supplier = suppliers[0]
                df.at[idx, 'aliexpress_link'] = best_supplier.get('url', '')
                df.at[idx, 'aliexpress_supplier_name'] = best_supplier.get('title', '')
                df.at[idx, 'aliexpress_price'] = best_supplier.get('price', 'N/A')
                
                if len(suppliers) > 1:
                    print(f"   Found {len(suppliers)} suppliers, using: {best_supplier.get('title', 'N/A')[:50]}")
            else:
                # Fallback to search URL
                df.at[idx, 'aliexpress_link'] = f"https://www.aliexpress.com/wholesale?SearchText={requests.utils.quote(product_name)}"
                print(f"   Using search URL (no direct products found)")
        
        # Progress update every 10 products
        if (idx + 1) % 10 == 0:
            print(f"\n   Progress: {idx + 1}/{len(df)} products processed...")
    
    # Reorder columns for better readability
    column_order = [
        'product_name',
        'demand_score',
        'competition_score',
        'final_score',
        'source_signals_used',
        'google_shopping_link',
        'amazon_link',
        'aliexpress_link',
        'aliexpress_supplier_name',
        'aliexpress_price',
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
    print(f"   Products with AliExpress links: {df['aliexpress_link'].notna().sum()}")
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
