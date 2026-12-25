"""Render original UMG brushes, leaving live translated text to the game."""
from pathlib import Path
import json
import sys
from original_widgets import Widgets

def export(folder, output):
    widget = Widgets(Path('.local/original-full'))
    layers = json.loads((folder/'layouts.json').read_bytes())['layers']
    output.mkdir(exist_ok=True)
    for name, layer in layers.items():
        if not name.startswith('lcd_') and name not in ('status_check','status_back','select_glass','challenge_bonus','round_info'):
            continue
        items = layer['primitives']
        if not any('text' in p for p in items):
            continue
        brushes = [p for p in items if 'text' not in p or p['text'] in ('◀','▶')]
        if name.startswith('lcd_volume_'):
            # Label above each channel instead of squeezing a full name into
            # the original 38px slot. Keep the horizontal drag span unchanged.
            for item in brushes:
                x,y,_,_=item["rect"]
                if item['source_widget'] in ('NavButton','LeftArrowText','RightArrowText','Slider') and 100 <= y/4.8 < 137:
                    item['rect'][1] += (17 if y/4.8 < 120 else 35)*4.8
        image = widget.render(brushes,tuple(layer['canvas']),tuple(layer['viewport']))
        # Preserve the trimmed origin used by the shared widget index.
        x,y = layer['origin']
        if x or y:
            image=image.crop((x,y,*image.size))
        file = output/(name+'.png')
        image.save(file)
        ext = 'rgba8' if name.startswith('lcd_') else 'rgba4'
        file.with_suffix('.t3s').write_text(f'-f {ext} -z lzss {file.name}\n',encoding='ascii')

if __name__=='__main__':
    export(*map(Path,sys.argv[1:]))
