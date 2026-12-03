import { ScatterChart, Scatter, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell, LabelList } from 'recharts';
import { Network } from 'lucide-react';

const CLUSTER_COLORS = [
  'var(--cluster-0)',
  'var(--cluster-1)',
  'var(--cluster-2)',
  'var(--cluster-3)',
  'var(--cluster-4)',
  'var(--cluster-5)',
];

function CustomTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const data = payload[0].payload;
  return (
    <div className="cluster-tooltip">
      <div className="label">{data.name}</div>
      <div className="detail">Cluster {data.cluster + 1}</div>
    </div>
  );
}

export default function ClusterPlot({ clusters }) {
  if (!clusters || clusters.length === 0) {
    return (
      <div className="cluster-section">
        <div className="cluster-plot-container">
          <div className="cluster-empty">
            <Network />
            <p>Upload PDFs to see document clusters</p>
          </div>
        </div>
      </div>
    );
  }

  // Get unique cluster IDs for legend
  const uniqueClusters = [...new Set(clusters.map(c => c.cluster))].sort((a, b) => a - b);

  // Pad axis domains so single-document (0, 0) or collinear 2-document points center cleanly
  const xs = clusters.map(c => c.x);
  const ys = clusters.map(c => c.y);
  const xMin = Math.min(...xs);
  const xMax = Math.max(...xs);
  const yMin = Math.min(...ys);
  const yMax = Math.max(...ys);
  const xPad = xMax === xMin ? 1 : (xMax - xMin) * 0.25;
  const yPad = yMax === yMin ? 1 : (yMax - yMin) * 0.25;
  const xDomain = [xMin - xPad, xMax + xPad];
  const yDomain = [yMin - yPad, yMax + yPad];

  return (
    <div className="cluster-section">
      <div className="cluster-plot-container">
        <ResponsiveContainer width="100%" height={240}>
          <ScatterChart margin={{ top: 20, right: 30, bottom: 24, left: 30 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" />
            <XAxis
              type="number"
              dataKey="x"
              domain={xDomain}
              tick={false}
              axisLine={{ stroke: 'var(--border-color)' }}
              tickLine={false}
            />
            <YAxis
              type="number"
              dataKey="y"
              domain={yDomain}
              tick={false}
              axisLine={{ stroke: 'var(--border-color)' }}
              tickLine={false}
            />
            <Tooltip content={<CustomTooltip />} cursor={false} />
            <Scatter data={clusters} fill="var(--accent-primary)" isAnimationActive={false}>
              {clusters.map((entry, index) => (
                <Cell
                  key={index}
                  fill={CLUSTER_COLORS[entry.cluster % CLUSTER_COLORS.length]}
                  r={8}
                  stroke="rgba(255,255,255,0.1)"
                  strokeWidth={1}
                />
              ))}
              <LabelList dataKey="name" position="bottom" style={{ fontSize: 10, fill: 'var(--text-muted)' }} />
            </Scatter>
          </ScatterChart>
        </ResponsiveContainer>
      </div>

      <div className="cluster-legend">
        {uniqueClusters.map(id => (
          <div key={id} className="legend-item">
            <span
              className="legend-dot"
              style={{ background: CLUSTER_COLORS[id % CLUSTER_COLORS.length] }}
            />
            Cluster {id + 1}
          </div>
        ))}
      </div>
    </div>
  );
}
