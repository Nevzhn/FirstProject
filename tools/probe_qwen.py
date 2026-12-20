"""Probe the local vLLM image limit using synthetic frames. Python standard library only."""
import argparse
import base64
import json
import os
import struct
import time
import urllib.error
import urllib.request
import zlib


def frame(*positions, size=384):
    def chunk(name, data):
        return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))

    width = size * len(positions)
    header = struct.pack('>IIBBBBB', width, size, 8, 2, 0, 0, 0)
    pixels = bytearray()
    for y in range(size):
        pixels.append(0)
        for col in range(width):
            panel, i = divmod(col, size)
            x = positions[panel] * size / 384
            if i < 3 or i >= size - 3:
                pixels.extend((45, 45, 45))
                continue
            pixels.extend((220, 32, 24) if (i-x)**2 + (y-size/2)**2 < (40*size/384)**2 else (245, 245, 245))
    png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) +
           chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b''))
    return {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + base64.b64encode(png).decode()}}


def main():
    url = os.getenv('QWEN_URL', 'http://127.0.0.1:8002').rstrip('/') + '/v1/chat/completions'
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--position', action='store_true', help='Проверить локализацию центра на отдельных кадрах')
    mode.add_argument('--strip', action='store_true', help='Собрать кадры в одно изображение')
    parser.add_argument('--compact', action='store_true', help='224 вместо 384 пикселей на кадр')
    args = parser.parse_args()
    size = 224 if args.compact else 384
    cases = [([64], 'unknown'), ([64, 320], 'right'), ([320, 236, 148, 64], 'left'),
             ([64, 148, 236, 320], 'right'), ([148] * 4, 'still')]
    field = 'position' if args.position else 'direction'
    labels = ['left', 'right', 'still', 'unknown']
    if args.position:
        labels = ['A', 'B', 'C', 'D', 'unknown']
        cases = [([x], labels[x // 96]) for x in (64, 236, 320, 148, 48, 304, 128, 256, 336, 160, 208, 80)]
    schema = {'type': 'object', 'additionalProperties': False, 'required': [field],
              'properties': {field: {'type': 'string', 'enum': labels}}}
    correct = invalid = 0
    for positions, expected in cases:
        layout = ('Панели разделены вертикальными линиями. Порядок слева направо. '
                  if args.strip and len(positions) > 1 else 'Кадры в порядке времени. ')
        prompt = (f'{layout}Кадров: {len(positions)}. Сравни положение красного круга относительно '
                  'левой границы СВОЕГО кадра в начале и конце. Верни только JSON с полем direction. '
                  'Смещение вправо — right, влево — left, позиция неизменна — still, '
                  'один кадр или недостаточно данных — unknown.')
        if args.position:
            prompt = ('Мысленно раздели изображение на четыре равные вертикальные полосы слева направо: '
                      'A, B, C, D. В какой полосе находится центр красного круга? '
                      'Верни только JSON с полем position. Если определить нельзя, выбери unknown.')
        images = [frame(*positions, size=size)] if args.strip else [frame(x, size=size) for x in positions]
        content = [{'type': 'text', 'text': prompt}, *images]
        payload = {'model': os.getenv('QWEN_MODEL', 'qwen-vl'), 'temperature': 0, 'max_tokens': 64,
                   'structured_outputs': {'json': schema},
                   'messages': [{'role': 'user', 'content': content}]}
        req = urllib.request.Request(url, json.dumps(payload).encode(), {'Content-Type': 'application/json'})
        if args.position:
            print(f'Центр: {positions[0]/384:.1%} ширины. Эталон: {expected}', flush=True)
        else:
            print('Кадров:', len(positions), 'Изображений:', len(images), 'Эталон:', expected, flush=True)
        start = time.monotonic()
        try:
            with client.open(req, timeout=180) as response:
                result = json.load(response)
        except urllib.error.HTTPError as error:
            print('HTTP', error.code, error.read(400).decode(errors='replace'))
            return 1
        except (OSError, ValueError) as error:
            print('Запрос не выполнен:', error)
            return 1
        choice = result['choices'][0]
        print('Секунд:', round(time.monotonic()-start, 2), 'Токены:', result.get('usage'),
              'Завершение:', choice.get('finish_reason'), flush=True)
        try:
            answer = json.loads(choice['message']['content'])
            if (choice.get('finish_reason') != 'stop' or not isinstance(answer, dict)
                    or set(answer) != {field} or answer[field] not in labels):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            invalid += 1
            print('Незавершённый или некорректный ответ', flush=True)
            continue
        match = answer[field] == expected
        correct += int(match)
        print('Ответ:', answer[field], 'OK' if match else 'ОШИБКА', flush=True)
    print(f'Верно: {correct}/{len(cases)}. Некорректных ответов: {invalid}.')
    return int(invalid > 0)


if __name__ == '__main__':
    raise SystemExit(main())
