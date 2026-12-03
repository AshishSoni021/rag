# Bibliography and Technical References

This document catalogs the academic literature, open-source software libraries, frameworks, and AI models utilized in the design, development, and evaluation of **DocIntel**.

---

## 1. Academic & Algorithmic Literature

### 1.1 Dense Retrieval and Semantic Search
* **Citation:** Reimers, N., & Gurevych, I. (2019). *Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks.* Proceedings of the 2019 Conference on Empirical Methods in Natural Language Processing and the 9th International Joint Conference on Natural Language Processing (EMNLP-IJCNLP), 3982–3992.
  * **Link:** [arXiv:1908.10084](https://arxiv.org/abs/1908.10084)
  * **Role in DocIntel:** Provides the foundational Siamese network framework to compute dense, fixed-dimensional sentence and document vectors that can be directly compared via cosine similarity.

* **Citation:** Wang, W., Wei, F., Dong, L., Bao, H., Yang, N., & Zhou, M. (2020). *MiniLM: Deep Self-Attention Distillation for Task-Agnostic Compression of Pre-Trained Transformers.* Advances in Neural Information Processing Systems (NeurIPS) 33, 5776–5788.
  * **Link:** [arXiv:2002.10957](https://arxiv.org/abs/2002.10957)
  * **Role in DocIntel:** Establishes the transformer model distillation technique behind the `all-MiniLM-L6-v2` model, enabling high-quality semantic representations on low-compute local environments.

### 1.2 Unsupervised Machine Learning
* **Citation:** MacQueen, J. (1967). *Some Methods for Classification and Analysis of Multivariate Observations.* Proceedings of the Fifth Berkeley Symposium on Mathematical Statistics and Probability, 1, 281–297.
  * **Link:** [Project Euclid](https://projecteuclid.org/ebooks/berkeley-symposium-on-mathematical-statistics-and-probability/Proceedings-of-the-Fifth-Berkeley-Symposium-on-Mathematical-Statistics/chapter/Some-methods-for-classification-and-analysis-of-multivariate-observations/bsmsp/1200512992)
  * **Role in DocIntel:** Defines the K-Means clustering algorithm used to partition multi-document vector representations into discrete semantic topic groups.

* **Citation:** Pearson, K. (1901). *On Lines and Planes of Closest Fit to Systems of Points in Space.* Philosophical Magazine, Series 6, 2(11), 559–572.
  * **Link:** [Taylor & Francis Online](https://www.tandfonline.com/doi/abs/10.1080/14786440109462720)
  * **Role in DocIntel:** Introduces the Principal Component Analysis (PCA) methodology utilized to project the 384-dimensional document vectors onto a 2D coordinate system for visualization.

### 1.3 Retrieval-Augmented Generation (RAG)
* **Citation:** Lewis, P., Perez, E., Piktus, A., Petroni, F., Karpukhin, V., Goyal, N., ... & Kiela, D. (2020). *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks.* Advances in Neural Information Processing Systems (NeurIPS) 33, 9459–9474.
  * **Link:** [arXiv:2005.11401](https://arxiv.org/abs/2005.11401)
  * **Role in DocIntel:** Lays the theoretical foundation for augmenting large language models with external database indices (in this case, ChromaDB) to mitigate hallucination and improve factuality.

---

## 2. Core Frameworks & Python Backend Libraries

| Library | Primary Use Case in DocIntel | Official Website / Reference |
| :--- | :--- | :--- |
| **FastAPI** | Creates asynchronous REST API endpoints and SSE endpoints. | [fastapi.tiangolo.com](https://fastapi.tiangolo.com) |
| **Uvicorn** | Serves as the asynchronous gateway server (ASGI). | [www.uvicorn.org](https://www.uvicorn.org) |
| **ChromaDB** | Acts as the local persistent vector database. | [www.trychroma.com](https://www.trychroma.com) |
| **LangChain** | Manages LLM wrappers, embedding pipelines, and character splitters. | [python.langchain.com](https://python.langchain.com) |
| **Scikit-learn** | Computes K-Means clustering labels and PCA matrix projections. | [scikit-learn.org](https://scikit-learn.org) |
| **Sentence-Transformers**| Downloads and executes local Hugging Face transformer models. | [sbert.net](https://www.sbert.net) |
| **pypdf** | Extracts raw text layout patterns page-by-page from PDFs. | [pypdf.readthedocs.io](https://pypdf.readthedocs.io) |
| **NumPy** | Performs vector mathematical transformations (arithmetic mean). | [numpy.org](https://numpy.org) |
| **SSE-Starlette** | Builds Server-Sent Event (SSE) token generator streams. | [GitHub repository](https://github.com/sysid/sse-starlette) |

---

## 3. Frontend Technology & Visual Libraries

| Tool / Library | Role in Frontend Dashboard | Reference URL |
| :--- | :--- | :--- |
| **React** | Orchestrates modular UI components and core application states. | [react.dev](https://react.dev) |
| **Vite** | Fast local build tool and Hot Module Replacement (HMR) server. | [vite.dev](https://vite.dev) |
| **Recharts** | Renders the SVG-based 2D scatter plot visualization. | [recharts.org](https://recharts.org) |
| **Lucide React** | Delivers modern, consistent UI iconography. | [lucide.dev](https://lucide.dev) |

---

## 4. Local AI Models

> [!NOTE]
> All AI computation occurs entirely on the host client's CPU/GPU. No external API requests are performed during runtime execution.

### 4.1 Embedding Model
* **Model:** `all-MiniLM-L6-v2`
* **Source:** Hugging Face Hub (via `langchain-huggingface`)
* **Output Dimensionality:** 384 dimensions
* **Sequence Length:** Max 256 tokens

### 4.2 Large Language Model Engine
* **Serving Platform:** Ollama (Local Server listening on port `11434`)
* **Default Model:** `ashish-gemma-4` (custom model build based on Google Gemma)
* **Alternative Configurations:** `llama3.1:8b` (Meta), `mistral:7b` (Mistral AI), `phi3:3.8b` (Microsoft)
