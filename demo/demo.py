import logging
from citation_map import generate_citation_map

if __name__ == '__main__':
    logging.basicConfig(level=logging.DEBUG)
    generate_citation_map("QcqE8tQAAAAJ", num_processes=1)
