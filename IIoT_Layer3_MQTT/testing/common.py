import argparse, getpass, os, ssl, threading, uuid

def parser(description, user):
    p=argparse.ArgumentParser(description=description)
    p.add_argument('--host',default='127.0.0.1'); p.add_argument('--port',type=int,default=1883)
    p.add_argument('--username',default=user); p.add_argument('--ca-file',help='Enable TLS with this CA certificate')
    return p

def connect(args, on_message=None, topic=None, qos=2):
    import paho.mqtt.client as mqtt
    c=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id='layer3-'+uuid.uuid4().hex,protocol=mqtt.MQTTv5)
    c.username_pw_set(args.username,os.environ.get('IIOT_TEST_PASSWORD') or getpass.getpass(f'MQTT password for {args.username}: '))
    if args.ca_file: c.tls_set(ca_certs=args.ca_file,cert_reqs=ssl.CERT_REQUIRED)
    ready=threading.Event(); errors=[]
    def connected(client,userdata,flags,reason,properties):
        if reason.is_failure: errors.append(str(reason)); ready.set()
        elif topic: client.subscribe(topic,qos=qos)
        else: ready.set()
    def subscribed(client,userdata,mid,reasons,properties):
        errors.extend(str(r) for r in reasons if r.is_failure); ready.set()
    c.on_connect=connected; c.on_subscribe=subscribed
    if on_message: c.on_message=on_message
    c.connect(args.host,args.port,60); c.loop_start()
    if not ready.wait(10) or errors:
        c.disconnect(); c.loop_stop(); raise RuntimeError('Connection/subscription failed: '+str(errors))
    return c
