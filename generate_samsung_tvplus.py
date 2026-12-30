#!/usr/bin/env python3
"""
Samsung TV Plus M3U and EPG Generator for TiviMate
Generates a static .m3u playlist and a gzipped .xml.gz EPG for use with TiviMate IPTV player
All channels are placed in a single category: "Fast Samsung"
"""

import os
import json
import gzip
import requests
from datetime import datetime, timezone
from io import BytesIO

# Configuration
APP_URL = 'https://i.mjh.nz/SamsungTVPlus/.channels.json.gz'
EPG_URL = 'https://i.mjh.nz/SamsungTVPlus/{region}.xml.gz'
PLAYBACK_URL = 'https://jmp2.uk/{slug}'
TIMEOUT = (10, 30)  # connect, read timeouts
OUTPUT_DIR = 'output'
PLAYLIST_FILE = 'samsung_tvplus.m3u'
EPG_FILE = 'samsung_tvplus.xml.gz'
OLD_EPG_FILE = 'samsung_tvplus.xml'  # uncompressed file from earlier runs
MAX_FILE_BYTES = 100 * 1024 * 1024  # GitHub's per-file limit

# Every channel is written with this group-title
GROUP_TITLE = os.getenv('GROUP_TITLE', 'Fast Samsung')

# Default settings - can be overridden by environment variables
DEFAULT_REGIONS = os.getenv('REGIONS', 'all')  # comma-separated regions or 'all'
DEFAULT_GROUPS = os.getenv('GROUPS', '')  # source groups to include (empty = all); filters on ORIGINAL groups
INCLUDE_DRM = os.getenv('INCLUDE_DRM', 'true').lower() == 'true'
START_CHNO = int(os.getenv('START_CHNO', '1'))  # Starting channel number
SORT_BY = os.getenv('SORT_BY', 'chno')  # 'chno' or 'name'


def download_and_decompress(url):
    """Download and decompress gzipped content from URL"""
    print(f"Downloading {url}...")
    response = requests.get(url, timeout=TIMEOUT)
    response.raise_for_status()

    # Decompress gzipped content
    with gzip.GzipFile(fileobj=BytesIO(response.content)) as gz:
        return gz.read()


def get_channel_data():
    """Download and parse Samsung TV Plus channel data"""
    json_data = download_and_decompress(APP_URL)
    return json.loads(json_data)


def get_epg_data(region='all'):
    """Download EPG data for specified region"""
    url = EPG_URL.format(region=region)
    return download_and_decompress(url)


def filter_channels(data, regions, groups):
    """Filter channels based on regions and (original) groups"""
    if regions == ['all']:
        regions = list(data['regions'].keys())

    channels = {}
    for region in regions:
        if region in data['regions']:
            region_channels = data['regions'][region].get('channels', {})
            channels.update(region_channels)

    # Filter by original source groups if specified
    if groups:
        wanted = [g.lower() for g in groups]
        channels = {
            channel_id: channel
            for channel_id, channel in channels.items()
            if channel.get('group', '').lower() in wanted
        }

    return channels


def generate_m3u_playlist(data, channels):
    """Generate M3U playlist content"""
    lines = ['#EXTM3U']

    # Sort channels
    if SORT_BY == 'name':
        sorted_channels = sorted(channels.items(), key=lambda x: x[1]['name'].strip().lower())
    else:
        sorted_channels = sorted(channels.items(), key=lambda x: x[1].get('chno', 999999))

    current_chno = START_CHNO

    for channel_id, channel in sorted_channels:
        # Skip DRM channels if not including them
        if channel.get('license_url') and not INCLUDE_DRM:
            continue

        name = channel['name']
        logo = channel['logo']
        group = GROUP_TITLE  # all categories -> "Fast Samsung"
        url = PLAYBACK_URL.format(slug=data['slug'].format(id=channel_id))

        # Add DRM indicator if applicable
        if channel.get('license_url'):
            name = f"{name} [DRM]"

        # Use original channel number or sequential numbering
        if channel.get('chno') and START_CHNO == 1:
            chno = channel['chno']
        else:
            chno = current_chno
            current_chno += 1

        # Generate M3U entry
        extinf_line = (
            f'#EXTINF:-1 tvg-id="{channel_id}" tvg-name="{name}" '
            f'tvg-logo="{logo}" group-title="{group}" tvg-chno="{chno}"'
        )

        # Add DRM attributes if applicable
        if channel.get('license_url'):
            extinf_line += f' drm="true" license-url="{channel["license_url"]}"'

        extinf_line += f',{name}'

        lines.extend([extinf_line, url])

    return '\n'.join(lines)


def save_files(playlist_content, epg_content):
    """Save M3U and compressed EPG files to output directory"""
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # Save M3U playlist
    playlist_path = os.path.join(OUTPUT_DIR, PLAYLIST_FILE)
    with open(playlist_path, 'w', encoding='utf-8') as f:
        f.write(playlist_content)
    print(f"Saved playlist: {playlist_path}")

    # Save EPG as .xml.gz (mtime=0 so unchanged data gives an identical file)
    compressed = gzip.compress(epg_content, compresslevel=9, mtime=0)
    if len(compressed) >= MAX_FILE_BYTES:
        raise ValueError(f"Compressed EPG is {len(compressed):,} bytes, over GitHub's 100 MB limit")

    epg_path = os.path.join(OUTPUT_DIR, EPG_FILE)
    with open(epg_path, 'wb') as f:
        f.write(compressed)
    print(f"Saved EPG: {epg_path} ({len(compressed):,} bytes)")

    # Remove the old uncompressed EPG so git records its deletion
    old_path = os.path.join(OUTPUT_DIR, OLD_EPG_FILE)
    if os.path.exists(old_path):
        os.remove(old_path)
        print(f"Removed old EPG: {old_path}")

    return playlist_path, epg_path


def generate_readme():
    """Generate README with usage information"""
    readme_content = f"""# Samsung TV Plus for TiviMate

Generated on: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC

## Files

- `{PLAYLIST_FILE}` - M3U playlist file for TiviMate
- `{EPG_FILE}` - EPG (Electronic Program Guide) file, gzipped XML

## TiviMate Setup

1. In TiviMate, go to Settings → Playlists
2. Add a new playlist using the raw GitHub URL for the M3U file:
   ```
   https://raw.githubusercontent.com/YOUR_USERNAME/YOUR_REPO/main/output/{PLAYLIST_FILE}
   ```
3. For EPG, go to Settings → EPG and add:
   ```
   https://raw.githubusercontent.com/YOUR_USERNAME/YOUR_REPO/main/output/{EPG_FILE}
   ```

## Configuration

This playlist was generated with the following settings:
- Regions: {DEFAULT_REGIONS}
- Source groups filter: {DEFAULT_GROUPS if DEFAULT_GROUPS else 'All'}
- Category (group-title) for all channels: {GROUP_TITLE}
- Include DRM: {INCLUDE_DRM}
- Starting Channel Number: {START_CHNO}
- Sort By: {SORT_BY}

## Automatic Updates

This playlist is automatically updated daily at midnight UTC via GitHub Actions.

## Notes

- DRM-protected channels are marked with [DRM] suffix
- Some channels may require compatible players that support DRM
- EPG data is region-specific and updates daily
"""

    readme_path = os.path.join(OUTPUT_DIR, 'README.md')
    with open(readme_path, 'w', encoding='utf-8') as f:
        f.write(readme_content)
    print(f"Generated README: {readme_path}")


def main():
    """Main execution function"""
    print("Samsung TV Plus M3U/EPG Generator for TiviMate")
    print("=" * 50)

    try:
        # Parse configuration
        regions = [r.strip() for r in DEFAULT_REGIONS.split(',') if r.strip()]
        groups = [g.strip() for g in DEFAULT_GROUPS.split(',') if g.strip()] if DEFAULT_GROUPS else []

        print(f"Regions: {regions}")
        print(f"Source groups filter: {groups if groups else 'All'}")
        print(f"Output category: {GROUP_TITLE}")
        print(f"Include DRM: {INCLUDE_DRM}")
        print(f"Sort by: {SORT_BY}")
        print()

        # Get channel data
        data = get_channel_data()
        print(f"Downloaded channel data with {len(data.get('regions', {}))} regions")

        # Filter channels
        channels = filter_channels(data, regions, groups)
        print(f"Filtered to {len(channels)} channels")

        # Generate M3U playlist
        playlist_content = generate_m3u_playlist(data, channels)

        # Get EPG data (use first region or 'all')
        epg_region = regions[0] if len(regions) == 1 and regions[0] != 'all' else 'all'
        epg_content = get_epg_data(epg_region)
        print(f"Downloaded EPG data for region: {epg_region}")

        # Save files
        save_files(playlist_content, epg_content)

        # Generate README
        generate_readme()

        print("\nGeneration completed successfully!")
        print(f"Files saved in '{OUTPUT_DIR}' directory")

        # Print statistics
        playlist_lines = playlist_content.count('\n')
        channel_count = playlist_content.count('#EXTINF')
        drm_count = playlist_content.count('[DRM]')

        print(f"\nStatistics:")
        print(f"- Total channels: {channel_count}")
        print(f"- DRM channels: {drm_count}")
        print(f"- Playlist lines: {playlist_lines}")
        print(f"- EPG size (uncompressed): {len(epg_content):,} bytes")

    except Exception as e:
        print(f"Error: {e}")
        raise


if __name__ == '__main__':
    main()
