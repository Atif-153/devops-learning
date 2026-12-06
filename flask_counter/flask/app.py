import os
import redis
from flask import Flask

app = Flask(__name__)
cache = redis.Redis(
    host=os.getenv("REDIS_HOST", "redis"),
    port=int(os.getenv("REDIS_PORT", "6379")),
    password=os.getenv("REDIS_PASSWORD"),
)
instance = os.getenv("HOSTNAME", "unknown")

@app.route('/')
def welcome():
    return f"""
        <h1>Welcome to the Flask + Redis app!</h1>
        <p>Served by: {instance}</p>
        <a href="/count"><button>View visit count</button></a>
    """

@app.route('/count')
def count():
    visits = cache.incr("hits")
    return f"""
        <p>Visit {visits}, served by: {instance}</p>
        <a href="/"><button>Home</button></a>
    """

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)