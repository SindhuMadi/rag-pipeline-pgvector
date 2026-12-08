import json

import psycopg
from pgvector.psycopg import register_vector
from sentence_transformers import SentenceTransformer

from src.retrieve import DB, retrieve

SIZE = 500
OVERLAP = 75
K = 3
EXCLUDE = ["interviews"]


def is_strict_hit(row, q):
    """True if this ONE retrieved row is from an expected source and,
    when the question has must_contain, contains at least one phrase."""
    path, content, distance = row
    # TODO 1: if path is not in q["expected_sources"], return False
    # TODO 2: phrases = q.get("must_contain")
    #         if the question has no phrases, what should this return?
    # TODO 3: lowercase the content, then return True if ANY phrase
    #         (also lowercased) appears in it, otherwise False
    
    if path not in q["expected_sources"]:
        return False
    phrases = q.get("must_contain")
    if phrases is None:
        return True
    else:
        strict_hit = any(phrase.lower() in content.lower() for phrase in phrases)
        return strict_hit
    


def main():
    with open("eval/questions.json") as f:
        questions = json.load(f)

    model = SentenceTransformer("all-MiniLM-L6-v2")
    hits_path = 0
    hits_strict = 0
    
    
    with psycopg.connect(**DB, autocommit=True) as conn:
        register_vector(conn)
        for i, q in enumerate(questions, start=1):
            rows = retrieve(
                conn, model, q["question"], SIZE, OVERLAP,
                exclude_topics=EXCLUDE, k=K,
            )
             # rows look like (source_path, content, distance)
            strict_hit = False
            path_hit = False
            retrieved_paths = [row[0] for row in rows]
            if any(path in q["expected_sources"] for path in retrieved_paths):
                hits_path+=1
                path_hit = True
                print(f"{i} is a hit, retrieved path: {retrieved_paths}")
            else:
                print(f"{i} is a miss, retrieved paths: {retrieved_paths}, expected_sources: {q['expected_sources']}")
            
            if any(is_strict_hit(r,q) for r in rows):
                hits_strict+=1
                strict_hit = True
            
            
            print(f"question number: {i}, path hit: {path_hit}, strict hit: {strict_hit}")
            if path_hit and not strict_hit:
                [print(row[1][:150]) for row in rows]

            # TODO 4: path_hit -> any retrieved path in q["expected_sources"]
            #         (the check you already wrote)
            # TODO 5: strict_hit -> any(is_strict_hit(r, q) for r in rows)
            # TODO 6: add 1 to each counter when its check is true
            # TODO 7: print one line per question: its number, path yes/no,
            #         strict yes/no. When a ques	tion is a path hit but a
            #         strict miss, also print the first 150 characters of
            #         each retrieved chunk so you can read what came back

    # TODO 8: print both totals and both rates, labeled clearly
    
    print(f"Hits: {hits_path}, Strict Hits: {hits_strict}, Number of questions: {len(questions)}, Hit rate: {hits_path/len(questions):.0%}, Strict Hit rate: {hits_strict/len(questions):.0%}")
    # TODO 5: print hits, number of questions, and hit rate as a percentage


if __name__ == "__main__":
    main()