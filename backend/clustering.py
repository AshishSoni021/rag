import numpy as np
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA


def cluster_documents(
    doc_vectors: list[list[float]],
    doc_names: list[str],
    k: int | None = None,
) -> list[dict]:
    """Cluster document vectors and project to 2D.

    Args:
        doc_vectors: One mean-embedding vector per document.
        doc_names: Filenames, same order as doc_vectors.
        k: Number of clusters. Defaults to min(3, num_docs).

    Returns:
        List of {id, name, x, y, cluster} dicts.
    """
    n = len(doc_vectors)
    if n == 0:
        return []

    X = np.array(doc_vectors)

    # Clustering
    if k is None:
        k = min(3, n)
    k = max(1, min(k, n))  # clamp to valid range

    if n == 1:
        labels = [0]
        coords = [[0.0, 0.0]]
    else:
        kmeans = KMeans(n_clusters=k, random_state=42, n_init="auto")
        labels = kmeans.fit_predict(X).tolist()

        # Dimensionality reduction to 2D
        n_components = min(2, n, X.shape[1])
        pca = PCA(n_components=n_components)
        reduced = pca.fit_transform(X)

        if n_components == 1:
            coords = [[float(row[0]), 0.0] for row in reduced]
        else:
            coords = [[float(row[0]), float(row[1])] for row in reduced]

    results = []
    for i in range(n):
        results.append({
            "id": i + 1,
            "name": doc_names[i],
            "x": round(coords[i][0], 4),
            "y": round(coords[i][1], 4),
            "cluster": int(labels[i]),
        })
    return results
