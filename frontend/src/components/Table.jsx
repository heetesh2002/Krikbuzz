export default function Table({ board, user, loading }) {
  return (
    <div className="board">
      <h2>Leaderboard</h2>
      <p className="lede">Ranked by prediction points. It updates after every over.</p>
      {loading ? <div className="sk sk-row" /> : board.length === 0 ? (
        <div className="empty-inline">
          <p>No scored predictions yet. Predict the next over to get on the board.</p>
        </div>
      ) : (
        <ol className="rank">
          {board.map((r) => (
            <li key={r.user_id} className={user && r.user_id === user.id ? 'me' : ''}>
              <span className="pos">{r.rank}</span>
              <span className="who">{r.name}{user && r.user_id === user.id ? <em> (you)</em> : null}
                <small>{r.correct} exact of {r.predictions}</small></span>
              <b>{r.points}<small> pts</small></b>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
