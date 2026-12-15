import json
from fastapi import FastAPI
from api.routers.auth import auth_router
import asyncio
from dotenv import load_dotenv
# app=FastAPI(title="WebCraft-AI")
# app.include_router(auth_router)
load_dotenv()
from agent.niche_analyser import  niche_analyser_node

async def main():
    
    response=await niche_analyser_node({
        "brand_name":"Shohag's Business",
        "user_prompt":"I want a great website for my biriyani business.Our shop sells kacchi,mutton biriyani and tehri",
        "business_niche":"shop/restaurant"
    })

    print(json.dumps(response,indent=4))
    


if __name__=="__main__":
    asyncio.run(main=main())