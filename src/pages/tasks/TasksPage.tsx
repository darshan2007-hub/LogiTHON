import React, { useMemo, useState } from 'react';
import { LayoutList, Plus, Table2 } from 'lucide-react';
import { useApp } from '../../context/AppContext';
import { PageHeader } from '../../components/common/PageHeader';
import { SearchInput } from '../../components/common/SearchInput';
import { FilterDropdown } from '../../components/common/FilterDropdown';
import { TaskTable } from '../../components/tasks/TaskTable';
import { TaskForm } from '../../components/tasks/TaskForm';
import { StatusBadge } from '../../components/common/StatusBadge';
import { EmptyState } from '../../components/common/EmptyState';
import { LogisticsTask, TaskStatus } from '../../types';
import { formatShortDate, ROLE_LABELS } from '../../utils/formatters';
import { canManageTasks } from '../../utils/permissions';

export const TasksPage: React.FC = () => {
  const { user, tasks, shipments, createTask, updateTask, updateTaskStatus } = useApp();
  const canEditTasks = canManageTasks(user.role);

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [priorityFilter, setPriorityFilter] = useState('all');
  const [viewMode, setViewMode] = useState<'table' | 'list'>('table');
  const [formOpen, setFormOpen] = useState(false);
  const [editingTask, setEditingTask] = useState<LogisticsTask | null>(null);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return tasks.filter((t) => {
      if (statusFilter !== 'all' && t.status !== statusFilter) return false;
      if (priorityFilter !== 'all' && t.priority !== priorityFilter) return false;
      if (!q) return true;
      return (
        t.title.toLowerCase().includes(q) ||
        t.description.toLowerCase().includes(q) ||
        t.assignedStakeholder.toLowerCase().includes(q) ||
        t.shipmentRef.toLowerCase().includes(q)
      );
    });
  }, [tasks, search, statusFilter, priorityFilter]);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Operational Task Coordination"
        title="Tasks Management"
        description="Track and update handoff actions across exporters, forwarders, customs brokers, and shipping lines."
        actions={
          canEditTasks ? (
            <button
              type="button"
              onClick={() => {
                setEditingTask(null);
                setFormOpen(true);
              }}
              className="inline-flex items-center gap-2 rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BD411F]"
            >
              <Plus className="h-3.5 w-3.5" />
              Create Task
            </button>
          ) : undefined
        }
      />

      {/* Filters & View Mode Switch */}
      <div className="flex flex-col gap-3 border border-[#DDD8D0] bg-white p-4 lg:flex-row lg:items-center lg:justify-between">
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder="Search task title, assignee, or shipment..."
          className="w-full lg:max-w-sm"
        />

        <div className="flex flex-wrap items-center gap-2.5">
          <FilterDropdown
            label="Status"
            value={statusFilter}
            onChange={setStatusFilter}
            options={[
              { label: 'All', value: 'all' },
              { label: 'Pending', value: 'Pending' },
              { label: 'In Progress', value: 'In Progress' },
              { label: 'Under Review', value: 'Under Review' },
              { label: 'Blocked', value: 'Blocked' },
              { label: 'Completed', value: 'Completed' },
            ]}
          />

          <FilterDropdown
            label="Priority"
            value={priorityFilter}
            onChange={setPriorityFilter}
            options={[
              { label: 'All', value: 'all' },
              { label: 'Urgent', value: 'Urgent' },
              { label: 'High', value: 'High' },
              { label: 'Medium', value: 'Medium' },
              { label: 'Low', value: 'Low' },
            ]}
          />

          <div className="inline-flex border border-[#DDD8D0] bg-[#FAF8F5]">
            <button
              type="button"
              onClick={() => setViewMode('table')}
              aria-label="Table view"
              className={`inline-flex items-center gap-1 px-2.5 py-2 text-xs font-medium ${
                viewMode === 'table'
                  ? 'bg-[#1A1A1A] text-white'
                  : 'text-[#57534E] hover:text-[#1A1A1A]'
              }`}
            >
              <Table2 className="h-3.5 w-3.5" />
              Table
            </button>
            <button
              type="button"
              onClick={() => setViewMode('list')}
              aria-label="List view"
              className={`inline-flex items-center gap-1 px-2.5 py-2 text-xs font-medium ${
                viewMode === 'list'
                  ? 'bg-[#1A1A1A] text-white'
                  : 'text-[#57534E] hover:text-[#1A1A1A]'
              }`}
            >
              <LayoutList className="h-3.5 w-3.5" />
              List
            </button>
          </div>
        </div>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No tasks found"
          description="No operational tasks match your active filters."
        />
      ) : viewMode === 'table' ? (
        <TaskTable
          tasks={filtered}
          onStatusChange={updateTaskStatus}
          onEdit={
            canEditTasks
              ? (task) => {
                  setEditingTask(task);
                  setFormOpen(true);
                }
              : undefined
          }
        />
      ) : (
        <div className="divide-y divide-[#DDD8D0] border border-[#DDD8D0] bg-white">
          {filtered.map((task) => (
            <div
              key={task.id}
              className="flex flex-col gap-4 p-5 md:flex-row md:items-center md:justify-between hover:bg-[#FAF8F5] transition-colors"
            >
              <div className="space-y-1.5 max-w-2xl">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-[#D94E28]">
                    {task.shipmentRef}
                  </span>
                  <StatusBadge status={task.priority} />
                  <StatusBadge status={task.status} />
                </div>
                <h3 className="text-sm font-semibold text-[#1A1A1A]">{task.title}</h3>
                <p className="text-xs text-[#57534E]">{task.description}</p>
                <p className="text-[11px] text-[#77736D]">
                  Assigned to <strong className="text-[#1A1A1A]">{task.assignedStakeholder}</strong> (
                  {ROLE_LABELS[task.assignedRole]}) · Due {formatShortDate(task.dueDate)}
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <select
                  value={task.status}
                  onChange={(e) =>
                    updateTaskStatus(task.id, e.target.value as TaskStatus)
                  }
                  className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-2.5 py-1.5 text-xs font-medium text-[#1A1A1A]"
                >
                  <option value="Pending">Pending</option>
                  <option value="In Progress">In Progress</option>
                  <option value="Under Review">Under Review</option>
                  <option value="Completed">Completed</option>
                  <option value="Blocked">Blocked</option>
                </select>
                {canEditTasks && (
                  <button
                    type="button"
                    onClick={() => {
                      setEditingTask(task);
                      setFormOpen(true);
                    }}
                    className="rounded-sm border border-[#DDD8D0] bg-white px-3 py-1.5 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
                  >
                    Edit
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      <TaskForm
        open={formOpen}
        shipments={shipments}
        initialTask={editingTask}
        onClose={() => setFormOpen(false)}
        onSubmit={(payload) => {
          if (editingTask) {
            updateTask(editingTask.id, payload);
          } else {
            createTask(payload);
          }
        }}
      />
    </div>
  );
};
