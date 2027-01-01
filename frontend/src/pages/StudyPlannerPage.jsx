import { memo, useCallback, useEffect, useRef, useState } from 'react'
import {
  StudyPlanUnauthenticatedError,
  StudyPlanConflictError,
  fetchPlans,
  createPlan,
  deletePlan,
  addTask,
  updateTask,
  deleteTask,
} from '../services/studyPlannerService'
import './StudyPlannerPage.css'

const PAGE_STATUS = Object.freeze({ LOADING: 'loading', READY: 'ready', ERROR: 'error', UNAUTH: 'unauth' })

/* Plan titles and task drafts are owned by their own form so a keystroke never
   re-renders the plan list or every task row. */
const PlanComposer = memo(function PlanComposer({ onCreate, disabled }) {
  const [title, setTitle] = useState('')

  const handleSubmit = async (event) => {
    event.preventDefault()
    const nextTitle = title.trim()
    if (!nextTitle || disabled) return
    const accepted = await onCreate(nextTitle)
    if (accepted) setTitle('')
  }

  return (
    <form onSubmit={handleSubmit} className="sp-create">
      <input aria-label="New plan title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="New plan title" />
      <button type="submit" disabled={disabled}>Create plan</button>
    </form>
  )
})

const TaskComposer = memo(function TaskComposer({ planId, planTitle, onAdd, disabled }) {
  const [draft, setDraft] = useState('')

  const handleSubmit = async () => {
    const submitted = draft
    const title = submitted.trim()
    if (!title || disabled) return
    const accepted = await onAdd(planId, title)
    if (accepted) {
      setDraft((current) => (current === submitted ? '' : current))
    }
  }

  return (
    <div className="sp-add-task">
      <input
        aria-label={`New task for ${planTitle}`}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        placeholder="New task"
      />
      <button onClick={handleSubmit} disabled={disabled}>Add task</button>
    </div>
  )
})

const TaskRow = memo(function TaskRow({ task, onToggle, onDelete }) {
  return (
    <li className={task.status === 'completed' ? 'done' : ''}>
      <label>
        <input type="checkbox" checked={task.status === 'completed'} onChange={() => onToggle(task)} />
        {task.title}
      </label>
      <button onClick={() => onDelete(task.id)}>×</button>
    </li>
  )
})

const PlanCard = memo(function PlanCard({
  plan,
  isTaskPending,
  onDeletePlan,
  onAddTask,
  onToggleTask,
  onDeleteTask,
}) {
  return (
    <div className="sp-plan">
      <div className="sp-plan-header">
        <h2>{plan.title}</h2>
        <button onClick={() => onDeletePlan(plan.id)}>Delete</button>
      </div>
      <ul>
        {(plan.tasks || []).map((task) => (
          <TaskRow key={task.id} task={task} onToggle={onToggleTask} onDelete={onDeleteTask} />
        ))}
      </ul>
      <TaskComposer planId={plan.id} planTitle={plan.title} onAdd={onAddTask} disabled={isTaskPending} />
    </div>
  )
})

export default function StudyPlannerPage() {
  const [status, setStatus] = useState(PAGE_STATUS.LOADING)
  const [plans, setPlans] = useState([])
  const [error, setError] = useState(null)
  const [refreshError, setRefreshError] = useState(null)
  const [mutationErrors, setMutationErrors] = useState({})
  const [pending, setPending] = useState({ plans: false, tasks: {} })
  const requestIdRef = useRef(0)
  const [refreshing, setRefreshing] = useState(false)

  const setMutationError = useCallback((key, err) => {
    setMutationErrors((prev) => ({ ...prev, [key]: err }))
  }, [])
  const clearMutationError = useCallback((key) => {
    setMutationErrors((prev) => {
      if (!(key in prev)) return prev
      const next = { ...prev }
      delete next[key]
      return next
    })
  }, [])

  const load = useCallback(async (initial = false) => {
    const thisRequest = ++requestIdRef.current
    if (initial) setStatus(PAGE_STATUS.LOADING)
    else setRefreshing(true)
    try {
      const data = await fetchPlans()
      if (thisRequest !== requestIdRef.current) return
      setPlans(data)
      if (initial) {
        setError(null)
        setMutationErrors({})
        setStatus(PAGE_STATUS.READY)
      } else {
        setRefreshError(null)
      }
    } catch (caught) {
      if (thisRequest !== requestIdRef.current) return
      if (caught instanceof StudyPlanUnauthenticatedError) {
        setStatus(PAGE_STATUS.UNAUTH)
        return
      }
      if (initial) {
        setError(caught)
        setStatus(PAGE_STATUS.ERROR)
      } else {
        setRefreshError(caught)
      }
    } finally {
      if (thisRequest === requestIdRef.current) setRefreshing(false)
    }
  }, [])

  useEffect(() => {
    const id = setTimeout(() => { void load(true) }, 0)
    return () => clearTimeout(id)
  }, [load])

  const handleCreatePlan = useCallback(async (title) => {
    if (!title.trim() || pending.plans) return false
    const opKey = 'create-plan'
    setPending((p) => ({ ...p, plans: true }))
    try {
      await createPlan({ title: title.trim() })
      clearMutationError(opKey)
      await load(false)
      return true
    } catch (caught) {
      setMutationError(opKey, caught)
      return false
    } finally {
      setPending((p) => ({ ...p, plans: false }))
    }
  }, [clearMutationError, load, pending.plans, setMutationError])

  const handleDeletePlan = useCallback(async (id) => {
    if (pending.plans) return
    const plan = plans.find((p) => p.id === id)
    const taskIds = (plan?.tasks || []).map((t) => t.id)
    const opKey = `delete-plan:${id}`
    setPending((p) => ({ ...p, plans: true }))
    try {
      await deletePlan(id)
      setMutationErrors((prev) => {
        const next = { ...prev }
        delete next[opKey]
        delete next[`add-task:${id}`]
        for (const tid of taskIds) {
          delete next[`toggle-task:${tid}`]
          delete next[`delete-task:${tid}`]
        }
        return next
      })
      await load(false)
    } catch (caught) {
      setMutationError(opKey, caught)
    } finally {
      setPending((p) => ({ ...p, plans: false }))
    }
  }, [load, pending.plans, plans, setMutationError])

  const handleAddTask = useCallback(async (planId, title) => {
    if (!title.trim() || pending.tasks[planId]) return false
    const opKey = `add-task:${planId}`
    setPending((p) => ({ ...p, tasks: { ...p.tasks, [planId]: true } }))
    try {
      await addTask(planId, { title: title.trim() })
      clearMutationError(opKey)
      await load(false)
      return true
    } catch (caught) {
      setMutationError(opKey, caught)
      return false
    } finally {
      setPending((p) => ({ ...p, tasks: { ...p.tasks, [planId]: false } }))
    }
  }, [clearMutationError, load, pending.tasks, setMutationError])

  const handleToggleTask = useCallback(async (task) => {
    const opKey = `toggle-task:${task.id}`
    try {
      await updateTask(task.id, { status: task.status === 'completed' ? 'reopened' : 'completed', version: task.version })
      clearMutationError(opKey)
      await load(false)
    } catch (caught) {
      if (caught instanceof StudyPlanConflictError) {
        await load(false)
        setMutationError(opKey, caught)
        return
      }
      setMutationError(opKey, caught)
    }
  }, [clearMutationError, load, setMutationError])

  const handleDeleteTask = useCallback(async (id) => {
    const opKey = `delete-task:${id}`
    try {
      await deleteTask(id)
      clearMutationError(opKey)
      await load(false)
    } catch (caught) {
      setMutationError(opKey, caught)
    }
  }, [clearMutationError, load, setMutationError])

  if (status === PAGE_STATUS.LOADING) return <div className="sp-page"><p>Loading…</p></div>
  if (status === PAGE_STATUS.UNAUTH) return <div className="sp-page"><p>Please sign in to use the study planner.</p></div>
  if (status === PAGE_STATUS.ERROR) return <div className="sp-page"><p>Error: {String(error)}</p><button onClick={() => load(true)}>Retry</button></div>

  return (
    <div className="sp-page">
      <h1>Study Planner</h1>
      {refreshing && <p role="status" aria-live="polite" className="sp-refreshing">Refreshing…</p>}
      <PlanComposer onCreate={handleCreatePlan} disabled={pending.plans} />
      {Object.entries(mutationErrors).map(([key, err]) => (
        <p key={key} className="sp-error" role="alert">{String(err)}</p>
      ))}
      {refreshError && <div className="sp-refresh-error"><p>{String(refreshError)}</p><button onClick={() => load(false)}>Retry refresh</button></div>}
      {plans.length === 0 && <p>No plans yet.</p>}
      {plans.map((plan) => (
        <PlanCard
          key={plan.id}
          plan={plan}
          isTaskPending={Boolean(pending.tasks[plan.id])}
          onDeletePlan={handleDeletePlan}
          onAddTask={handleAddTask}
          onToggleTask={handleToggleTask}
          onDeleteTask={handleDeleteTask}
        />
      ))}
    </div>
  )
}
