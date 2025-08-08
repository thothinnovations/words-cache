from openai import OpenAI
client = OpenAI()

response = client.responses.create(
    model="gpt-4",
    input="Whats your favorite taylor swift song"

)

print(response.output_text)

