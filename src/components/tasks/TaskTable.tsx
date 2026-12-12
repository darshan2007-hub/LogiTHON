import React from 'react';
import { Edit2 } from 'lucide-react';
import { LogisticsTask, TaskStatus } from '../../types';
import { StatusBadge } from '../common/StatusBadge';
import { formatShortDate, ROLE_LABELS } from '../../utils/formatters';

interface TaskTableProps {
  tasks: LogisticsTask[];
  onStatusChange: (taskId: string, status: TaskStatus) => void;
  onEdit?: (task: LogisticsTask) => void;
}

const TASK_STATUSES: TaskStatus[] = [
  'Pending',
  'In Progress',
  'Under Review',
  'Completed',
  'Blocked',
];

export const TaskTable: React.FC<TaskTableProps> = ({
  tasks,
  onStatusChange,
  onEdit,
}) => {
  return (
    <div className="overflow-x-auto border border-[#DDD8D0] bg-white">
      <table className="w-full min-w-[740px] border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-[#DDD8D0] bg-[#F0EDE7]/70 text-[11px] font-semibold uppercase tracking-wider text-[#77736D]">
            <th className="px-4 py-3">Task</th>
            <th className="px-4 py-3">Shipment</th>
            <th className="px-4 py-3">Assigned Stakeholder</th>
            <th className="px-4 py-3">Due Date</th>
            <th className="px-4 py-3">Priority</th>
            <th className="px-4 py-3">Status</th>
            {onEdit && <th className="px-4 py-3 text-right">Edit</th>}
          </tr>
        </thead>
        <tbody className="divide-y divide-[#DDD8D0]">
          {tasks.map((task) => (
            <tr key={task.id} className="hover:bg-[#FAF8F5] transition-colors">
              <td className="px-4 py-3.5 max-w-xs">
                <p className="font-medium text-[#1A1A1A]">{task.title}</p>
                <p className="mt-0.5 text-xs text-[#77736D] line-clamp-1">
                  {task.description}
                </p>
              </td>
              <td className="px-4 py-3.5 font-mono text-xs font-medium text-[#1A1A1A] whitespace-nowrap">
                {task.shipmentRef}
              </td>
              <td className="px-4 py-3.5 text-xs">
                <p className="font-medium text-[#1A1A1A]">{task.assignedStakeholder}</p>
                <p className="text-[11px] text-[#77736D]">
                  {ROLE_LABELS[task.assignedRole]}
                </p>
              </td>
              <td className="px-4 py-3.5 text-xs tabular-nums text-[#57534E] whitespace-nowrap">
                {formatShortDate(task.dueDate)}
              </td>
              <td className="px-4 py-3.5 whitespace-nowrap">
                <StatusBadge status={task.priority} />
              </td>
              <td className="px-4 py-3.5 whitespace-nowrap">
                <select
                  aria-label={`Status for ${task.title}`}
                  value={task.status}
                  onChange={(e) =>
                    onStatusChange(task.id, e.target.value as TaskStatus)
                  }
                  className="rounded-sm border border-[#DDD8D0] bg-[#FAF8F5] px-2 py-1 text-xs font-medium text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none cursor-pointer"
                >
                  {TASK_STATUSES.map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>
              </td>
              {onEdit && (
                <td className="px-4 py-3.5 text-right">
                  <button
                    type="button"
                    onClick={() => onEdit(task)}
                    className="inline-flex items-center gap-1 rounded-sm border border-[#DDD8D0] bg-white px-2.5 py-1 text-xs text-[#1A1A1A] hover:bg-[#F0EDE7]"
                  >
                    <Edit2 className="h-3 w-3" />
                    Edit
                  </button>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};
