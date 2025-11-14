# Importacion de librerias necesarias
from machine import ADC, Pin, disable_irq, enable_irq, I2C
from time import sleep, time
import utime
from DIYables_MicroPython_LCD_I2C import LCD_I2C
import network
import uasyncio as asyncio
import socket
import web_server_async as websrv #Este es un documento que maneja todo lo relacionado con la pagina web
import onewire
from DIYables_MicroPython_DS18X20 import DS18X20

# --------- Definicion de parametros para RGB ---------
limite_color = 4000
sample_time = websrv.sample_time #Este valor se puede cambiar en la pagina web, esta predeterminado a 5

# --------- Pagina Web ------------
SSID = "IPhone E" #Estos valores se cambian segun la red WiFi a la que te conectes
PASSWORD = "123456766"
TIMEOUT_MS = 15000 #Tiempo maximo de espera para conectar a la red WiFi

wlan = network.WLAN(network.STA_IF)
wlan.active(True)
wlan.disconnect()           
wlan.connect(SSID, PASSWORD)

t0 = utime.ticks_ms()
while not wlan.isconnected() and utime.ticks_diff(utime.ticks_ms(), t0) < TIMEOUT_MS:
    utime.sleep_ms(500)

if wlan.isconnected():
    ip = wlan.ifconfig()[0]
    print("Connected, IP:", ip)  # verficacion de conexion

# ------------ Sensores ------------
SensorPin = ADC(Pin(32))   
TempPin = ADC(Pin(33))
LED = Pin(2, Pin.OUT)      
flow_pin = Pin(26, Pin.IN, Pin.PULL_UP)

ds_temp = Pin(27)
OneWire = onewire.OneWire(ds_temp)

DS18B20 = DS18X20(OneWire)
sensor_adresses = DS18B20.scan()

# ------------ Valores varios -----------
for adc in (SensorPin, TempPin):
    adc.atten(ADC.ATTN_11DB)     
    adc.width(ADC.WIDTH_12BIT)   

#------------ Calibracion y variables globales -----------
calibration_value = 21.34
ph_act = 0.0
temperature = 0.0
FlowFrequency = 0
DEBOUNCE_US = 200
PULSES_PER_LITER = 450
pulse_count = 0
last_pulse_us = 0
line_duration = 0

# --------- Pantalla ------------------
i2c = I2C(1, scl=Pin(21), sda=Pin(22), freq=400000)
lcd = LCD_I2C(i2c, 0x27, 4, 20)
lcd.backlight_on()
lcd.clear()

# ---------- RGB -------------------
i2c_RGB = I2C(1, scl=Pin(21), sda=Pin(22), freq=400000)
TCS34725_ADDR = 0x29
ENABLE_REG = 0x80
i2c_RGB.writeto_mem(TCS34725_ADDR, ENABLE_REG, bytes([0x03]))

# Se definen dos I2C los cuales pueden funcionar al mismo tiempo y utilizando el mismo pin

# ---------- Iniciar el caudalimetro -----------
def flow_isr(pin):
    global pulse_count, last_pulse_us
    now = utime.ticks_us()
    # debounce
    if last_pulse_us == 0 or utime.ticks_diff(now, last_pulse_us) >= DEBOUNCE_US:
        pulse_count += 1
        last_pulse_us = now

flow_pin.irq(trigger=Pin.IRQ_FALLING, handler=flow_isr)

last_sample_time = utime.ticks_ms()
last_pulse_snapshot = 0

# ----------- Funciones de lectura de sensores -------------
def leer_temperatura(sensor_adresses):
    DS18B20.convert_temp() # El sensor de temperatura da el resutlado directamente 
    for address in sensor_adresses:
        temperatura = DS18B20.read_temp(address)
    return temperatura

def leerPH(calibration_value):
    sumPH = 0
    for i in range(10):
        sumPH += SensorPin.read()
        sleep(0.02)
    avgPH = sumPH / 10.0
    volt_pH = avgPH * (3.3 / 4095.0) # Convertir lectura ADC a voltaje
    ph_base = 7 + ((2.5 - volt_pH) / calibration_value) # Estos parametros cambian por lo cual deben ser calibrados 
    return round(ph_base,3)

def leer_caudal():
    global last_sample_time, last_pulse_snapshot, pulse_count
    now_ms = utime.ticks_ms()
    irq_state = disable_irq()
    pulses_snapshot = pulse_count
    enable_irq(irq_state)

    delta_ms = utime.ticks_diff(now_ms, last_sample_time)
    if delta_ms <= 0:
        delta_ms = 1 # evitar division por cero

    pulses_since = pulses_snapshot - last_pulse_snapshot
    if pulses_since < 0:
        pulses_since = pulses_snapshot # manejar reinicio del contador

    liters = pulses_since / PULSES_PER_LITER # Convertir pulsos a litros
    minutes = delta_ms / 60000.0
    flow_lpm = liters / minutes if minutes > 0 else 0.0

    last_sample_time = now_ms
    last_pulse_snapshot = pulses_snapshot
    print(liters)
    return round(flow_lpm, 3)

def leer_RGB():
    CDATAL_REG = 0x94
    cdata_lsb = i2c_RGB.readfrom_mem(TCS34725_ADDR, CDATAL_REG, 1)
    cdata_msb = i2c_RGB.readfrom_mem(TCS34725_ADDR, CDATAL_REG + 1, 1)
    clear_data = (cdata_msb[0] << 8) | cdata_lsb[0]
    # En este caso se esta leyendo que tanta luz hay
    # Esta seccion se puede cambiar para adaptarse a las necesidades del proyecto
    return clear_data

def cambiar_pantalla(pH, Caudal, RGB, Temp):
    lcd.clear()
    sleep(0.5)
    lcd.set_cursor(0, 0);            
    lcd.print("Caudal: {0} L/min".format(Caudal));           
    lcd.set_cursor(0, 1);            
    lcd.print("pH: {0}".format(pH));  
    lcd.set_cursor(0, 2);            
    lcd.print("T x cama: {0}s".format(RGB));           
    lcd.set_cursor(0, 3);            
    lcd.print("T del agua: {0} C".format(Temp))    
    
    # Aca se hace el cambio en la pantalla LCD

    return 

async def bed_time(leer_RGB, limite_color, sample_time): # Es importante tener funciones asincronicas para no bloquear el loop principal
    if not callable(leer_RGB):
        raise TypeError("leer_RGB must be callable")
    while leer_RGB() < limite_color:
        await asyncio.sleep_ms(sample_time)
    start = utime.ticks_ms()
    while leer_RGB() >= limite_color:
        await asyncio.sleep_ms(sample_time)
    while leer_RGB() < limite_color:
        await asyncio.sleep_ms(sample_time)
    while leer_RGB() >= limite_color:
        await asyncio.sleep_ms(sample_time)
    end = utime.ticks_ms()
    print(utime.ticks_diff(end, start) / 1000)
    return utime.ticks_diff(end, start) / 1000

elapsed_s = 0

async def bed_time_call():
    global elapsed_s 
    while True:
        elapsed_s =round(await(bed_time(leer_RGB, limite_color, 10)),1)
        websrv.set_elapsed(elapsed_s)
        # Esta funcion asincronica es importante pues, este no es un valor que se esta mandando constantemente
        # sino que se actualiza cada vez que se detecta un ciclo
        # Si no fuera asincronica, bloquearia el loop principal o tendria que mandar un dato incesario cada "sample_time"

async def update_data(sample_time):
    while True:
        ph = round(leerPH(calibration_value),2)
        flow = round(leer_caudal(),2)
        temp = round(leer_temperatura(sensor_adresses), 2)

        cambiar_pantalla(ph, flow, elapsed_s, temp)

        websrv._latest['ph'] = ph
        websrv._latest['temp'] = temp
        websrv._latest['flow'] = flow
        websrv.log_row(ph, temp, flow)
        # Aca se crea el .json que se manda a la pagina web para ser actualizado y guardado en un CSV
        
        await asyncio.sleep(sample_time)

async def main():
    # Este es el loop principal asincronico
    # Toca iniciar el "update_data" y el la funcion asincrona de "bed_time"
    asyncio.create_task(websrv.start_server())
    await asyncio.gather(update_data(websrv.sample_time), bed_time_call())

# ----------------- Pagina web --------------
def start_web_server(port=80):
    addr = socket.getaddrinfo('0.0.0.0', port)[0][-1]
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(addr)
    s.listen(5)
    print("HTTP server listening on", addr)  # e.g. ('0.0.0.0', 80)

    # Funciones para manejar las peticiones HTTP

    while True:
        cl, client_addr = s.accept()
        try:
            cl_file = cl.makefile('rwb', 0)
            # read request line
            request_line = cl_file.readline()
            # consume request headers
            while True:
                h = cl_file.readline()
                if not h or h == b'\r\n':
                    break

            try:
                with open('pagina_web.html', 'rb') as f:
                    body = f.read()
                header = b"HTTP/1.0 200 OK\r\nContent-Type: text/html\r\nContent-Length: %d\r\n\r\n" % len(body)
                cl.send(header)
                cl.send(body)
            except Exception as e:
                err = b"HTTP/1.0 500 Internal Server Error\r\n\r\nInternal Server Error"
                cl.send(err)
        finally:
            try:
                cl.close()
            except:
                pass

# Aca se inicia el loop principal que corre indefinidamente
asyncio.run(main())