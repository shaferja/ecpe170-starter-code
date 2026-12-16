"""Activity 20: show that one recv() call can return several requests at once.

The client and the server both run in this one script, one line after
another. The label at the end of each line says which side runs it. In
Activity 21 they run as separate programs, in separate terminals.
"""

import socket
import time

PORT = 17000  # the course's usual service port

# Connect: the server listens, the client connects, and the server accepts.
server = socket.create_server(("127.0.0.1", PORT))                      # SERVER
client = socket.create_connection(("127.0.0.1", PORT))                  # CLIENT
conn, _ = server.accept()                                               # SERVER

# The client makes three separate sends. The third is only part of a request.
# Each send's bytes cross the connection from the client to the server's conn.
client.sendall(b'{"type":"query","request_id":"a","query":[1,2,3]}\n')  # CLIENT
client.sendall(b'{"type":"query","request_id":"b","query":[3,1,1]}\n')  # CLIENT
client.sendall(b'{"type":"query","request_id":"c","query":[0,')         # CLIENT

# The server is busy with other work for 0.2 s before it reads.
time.sleep(0.2)                                                         # SERVER

# The server makes ONE receive call and saves what it got for Step 4.
data = conn.recv(4096)                                                  # SERVER
print("recv() returned", len(data), "bytes:")                           # SERVER
print(data)                                                             # SERVER
with open("results/stream-bytes.bin", "wb") as f:                       # SERVER
    f.write(data)                                                       # SERVER

# Both sides close their sockets.
for s in (conn, client, server):                                        # BOTH
    s.close()                                                           # BOTH
