#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Симулятор и Кодек CAN/UART для Dongfeng iX7 (DFSK F517-G)
Этот скрипт демонстрирует кодирование и декодирование пакетов климата и кузова.
Полезен для интеграции с HMI на Avalonia UI или Modbus-симулятором.
"""

import sys

# Настройка вывода UTF-8
sys.stdout.reconfigure(encoding='utf-8')

class DFSK_CAN_Codec:
    @staticmethod
    def decode_can_306(data_bytes):
        """
        Декодирование CAN-кадра ID 0x306 (Двери, Климат)
        :param data_bytes: list или bytes длиной 8
        :return: dict с параметрами кузова и климата
        """
        if len(data_bytes) < 8:
            raise ValueError("Длина CAN-кадра должна быть не менее 8 байт")
            
        result = {}
        
        # Бот 0: Концевики дверей
        b0 = data_bytes[0]
        result['door_fl'] = bool(b0 & 0x01)
        result['door_fr'] = bool(b0 & 0x02)
        result['door_rl'] = bool(b0 & 0x04)
        result['door_rr'] = bool(b0 & 0x08)
        result['hood'] = bool(b0 & 0x10)
        result['trunk'] = bool(b0 & 0x20)
        
        # Байт 1 и 2: Температуры (Левая и Правая)
        def parse_temp(val):
            if val == 0x00:
                return "LO/OFF"
            elif val == 0xFE or val == 0xFD:
                return "LO"
            elif val == 0xFF:
                return "HI"
            else:
                # В зависимости от кодировки в CAN, температура может быть градусами или полуградусами
                return val / 2.0  # Например, 40 -> 20.0°C
                
        result['temp_left'] = parse_temp(data_bytes[1])
        result['temp_right'] = parse_temp(data_bytes[2])
        
        # Байт 3: Скорость обдува и режимы кондиционера
        b3 = data_bytes[3]
        result['fan_speed'] = b3 & 0x0F  # Младший полубайт: 0-7
        result['ac_on'] = bool(b3 & 0x10)
        result['auto_on'] = bool(b3 & 0x20)
        result['dual_on'] = bool(b3 & 0x40)
        result['recirculation'] = bool(b3 & 0x80)
        
        # Байт 4: Распределение потоков (направление обдува)
        b4 = data_bytes[4]
        modes = {
            0x01: "Лицо",
            0x02: "Лицо + Ноги",
            0x03: "Ноги",
            0x04: "Ноги + Стекло",
            0x05: "Стекло (Defrost)"
        }
        result['air_distribution'] = modes.get(b4, "Неизвестно")
        
        return result

    @staticmethod
    def encode_can_306(status):
        """
        Кодирование состояния в CAN-кадр 0x306
        :param status: dict с параметрами
        :return: bytearray длиной 8
        """
        data = bytearray(8)
        
        # Байт 0: Двери
        b0 = 0
        if status.get('door_fl'): b0 |= 0x01
        if status.get('door_fr'): b0 |= 0x02
        if status.get('door_rl'): b0 |= 0x04
        if status.get('door_rr'): b0 |= 0x08
        if status.get('hood'):    b0 |= 0x10
        if status.get('trunk'):   b0 |= 0x20
        data[0] = b0
        
        # Байт 1 и 2: Температуры
        def encode_temp(t):
            if t == "LO/OFF" or t == "LO":
                return 0x00
            elif t == "HI":
                return 0xFF
            try:
                return int(float(t) * 2)  # 20.0 -> 40
            except:
                return 0x00
                
        data[1] = encode_temp(status.get('temp_left', 22))
        data[2] = encode_temp(status.get('temp_right', 22))
        
        # Байт 3: Вентилятор и AC
        b3 = status.get('fan_speed', 0) & 0x0F
        if status.get('ac_on'): b3 |= 0x10
        if status.get('auto_on'): b3 |= 0x20
        if status.get('dual_on'): b3 |= 0x40
        if status.get('recirculation'): b3 |= 0x80
        data[3] = b3
        
        # Байт 4: Потоки
        modes = {
            "Лицо": 0x01,
            "Лицо + Ноги": 0x02,
            "Ноги": 0x03,
            "Ноги + Стекло": 0x04,
            "Стекло (Defrost)": 0x05
        }
        data[4] = modes.get(status.get('air_distribution'), 0x01)
        
        return data


class DFSK_UART_Codec:
    @staticmethod
    def calculate_checksum(length, cmd_id, payload):
        """
        Вычисление контрольной суммы UART кадра
        """
        total = length + cmd_id + sum(payload)
        return (total ^ 0xFF) & 0xFF

    @classmethod
    def encode_frame(cls, cmd_id, payload):
        """
        Кодирование данных в UART кадр с заголовком и контрольной суммой
        """
        frame = bytearray([0x2E, 0x2E])
        length = len(payload) + 3  # len + cmd_id + payload + checksum
        frame.append(length)
        frame.append(cmd_id)
        frame.extend(payload)
        
        checksum = cls.calculate_checksum(length, cmd_id, payload)
        frame.append(checksum)
        return frame

    @classmethod
    def decode_frame(cls, frame_bytes):
        """
        Декодирование UART кадра, проверка заголовка и чексуммы
        """
        if len(frame_bytes) < 5:
            return None, "Пакет слишком короткий"
        if frame_bytes[0] != 0x2E or frame_bytes[1] != 0x2E:
            return None, "Неверный заголовок пакета"
            
        length = frame_bytes[2]
        if len(frame_bytes) < length + 2:
            return None, "Длина пакета не соответствует заголовку"
            
        cmd_id = frame_bytes[3]
        payload = frame_bytes[4:-1]
        checksum = frame_bytes[-1]
        
        expected_checksum = cls.calculate_checksum(length, cmd_id, payload)
        if checksum != expected_checksum:
            return None, f"Неверная контрольная сумма (ожидалось 0x{expected_checksum:02x}, получено 0x{checksum:02x})"
            
        return {
            'cmd_id': cmd_id,
            'payload': list(payload)
        }, None


# --- ДЕМОНСТРАЦИЯ РАБОТЫ ---
if __name__ == "__main__":
    print("=== ДЕМО: Кодирование CAN-кадра 0x306 ===")
    car_status = {
        'door_fl': True,
        'door_fr': False,
        'door_rl': False,
        'door_rr': False,
        'hood': False,
        'trunk': True,
        'temp_left': 21.5,
        'temp_right': 23.0,
        'fan_speed': 4,
        'ac_on': True,
        'auto_on': False,
        'dual_on': True,
        'recirculation': False,
        'air_distribution': "Лицо + Ноги"
    }
    
    can_bytes = DFSK_CAN_Codec.encode_can_306(car_status)
    print(f"Исходное состояние авто: {car_status}")
    print(f"Сформированный CAN-кадр (8 байт): {list(can_bytes)} (Hex: {[f'0x{b:02x}' for b in can_bytes]})")
    
    print("\n=== ДЕМО: Декодирование CAN-кадра ===")
    decoded_status = DFSK_CAN_Codec.decode_can_306(can_bytes)
    print(f"Декодированное состояние: {decoded_status}")
    
    print("\n=== ДЕМО: Сборка UART пакета статуса климата 0x3D ===")
    # Формируем Payload для UART (6 байт согласно спецификации)
    # Байт 0: AC=1, A/C=1, AUTO=0, DUAL=1, Recirc=0 -> 11010000 -> 0xD0 (или 0x50 без DUAL/AUTO)
    # Байт 1: Left Temp: 21.5 -> 0x2B (43)
    # Байт 2: Right Temp: 23.0 -> 0x2E (46)
    # Байт 3: Fan=4, Mode=Face+Feet(0x02) -> 0x24
    # Байт 4: Defrost=0
    # Байт 5: 0x00 (резерв)
    payload_3d = [0xD0, 43, 46, 0x24, 0x00, 0x00]
    
    uart_packet = DFSK_UART_Codec.encode_frame(0x3D, payload_3d)
    print(f"UART Payload: {payload_3d}")
    print(f"Итоговый UART кадр для ГУ: {[f'0x{b:02x}' for b in uart_packet]}")
    
    print("\n=== ДЕМО: Разбор входящего UART кадра ===")
    decoded_uart, err = DFSK_UART_Codec.decode_frame(uart_packet)
    if err:
        print(f"Ошибка: {err}")
    else:
        print(f"Успешно разобрано: ID команды=0x{decoded_uart['cmd_id']:02x}, Payload={decoded_uart['payload']}")
